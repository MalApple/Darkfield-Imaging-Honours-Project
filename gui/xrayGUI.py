from tkinter import *
from tkinter import ttk
from tkinter import filedialog
from tkinter.scrolledtext import ScrolledText
from arduino_controller import ArduinoController

from saved_presets import load_presets, save_presets

import numpy as np
import os
import sys
import threading
import traceback

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import run_single_pair
import run_umpa
from region_viewer import open_region_viewer

# ARDUINO SETUP
arduino = None

def handle_arduino_message(message):
    print("Arduino:", message)
    if message.startswith("OK: homed"):
        root.after(0, on_homing_complete)



# Wrapping Widget
class WrappingLabel(Label):
    """Label that automatically wraps its text to fit the current widget width."""
    def __init__(self, master=None, **kwargs):
        super().__init__(master, **kwargs)
        self.bind('<Configure>', self._on_resize)

    def _on_resize(self, event):
        if event.width != self.cget('wraplength'):
            self.config(wraplength=event.width)


# WINDOW SETUP
root = Tk()
root.title("Darkfield Imaging Interface")
#root.iconbitmap('images/seal.ico')
root.geometry('860x860')


# FRAMES
root.columnconfigure(0, weight=1, uniform='cols')
root.columnconfigure(1, weight=1, uniform='cols')

home_frame = Frame(root)
info_frame = LabelFrame(root)
oper_frame = LabelFrame(root)
input_frame = LabelFrame(root, text='Image Inputs')
analysis_frame = LabelFrame(root, text='Analysis')
region_frame = LabelFrame(root, text='Regions (pixels)')
scan_frame = LabelFrame(root, text='Gamma Scan')
console_frame = Frame(root)

# Frame configuration
oper_frame.columnconfigure(0, weight=0)   # label column takes exactly the width its text needs
oper_frame.columnconfigure(1, weight=1)
oper_frame.columnconfigure(2, weight=1)
oper_frame.columnconfigure(3, weight=1)
info_frame.columnconfigure(0, weight=1)
info_frame.columnconfigure(1, weight=1)
info_frame.columnconfigure(2, weight=1, uniform='load_delete')
info_frame.columnconfigure(3, weight=1, uniform='load_delete')

root.rowconfigure(4, weight=1)

home_frame.grid(row=0, column=0, columnspan=2, sticky='ew')
info_frame.grid(row=1, column=0, sticky='nsew', padx=10, pady=5)
oper_frame.grid(row=1, column=1, sticky='nsew', padx=10, pady=5)
input_frame.grid(row=2, column=0, sticky='nsew', padx=10, pady=5)
analysis_frame.grid(row=2, column=1, sticky='nsew', padx=10, pady=5)
region_frame.grid(row=3, column=0, sticky='nsew', padx=10, pady=5)
scan_frame.grid(row=3, column=1, sticky='nsew', padx=10, pady=5)
console_frame.grid(row=4, column=0, columnspan=2, sticky='nsew', padx=10, pady=(0, 10))


# HOME FRAME
home_status_label = Label(
    home_frame,
    text='Not connected',
    font=("Helvetica", 11, 'bold'),
    fg='red'
)

simulate_var = BooleanVar(value=False)
port_var = StringVar(value='COM8' if sys.platform.startswith('win') else '/dev/ttyACM0')

def connect_clicked():
    global arduino
    if arduino is None:
        try:
            arduino = ArduinoController(
                port=port_var.get(),
                baudrate=9600,
                on_message=handle_arduino_message,
                on_position_change=handle_position_change,
                simulate=simulate_var.get()
            )
            arduino.connect()
        except Exception as e:
            print("Could not connect:", e)
            arduino = None
            return
        pos_value.config(text=str(arduino.position))
        connect_button.config(text='Disconnect')
        home_status_label.config(text='Connected — click Home', fg='red')
    else:
        for name in ('disconnect', 'close'):
            if hasattr(arduino, name):
                getattr(arduino, name)()
                break
        arduino = None
        set_controls_enabled(False)
        connect_button.config(text='Connect')
        home_status_label.config(text='Not connected', fg='red')

def home_clicked():
    if arduino is None:
        print("Connect first")
        return
    set_controls_enabled(False)
    home_button.config(state=DISABLED)
    home_status_label.config(text='Homing...', fg='orange')
    arduino.home()

def on_homing_complete():
    home_status_label.config(text='Homed', fg='green')
    home_button.config(state=NORMAL)
    set_controls_enabled(True)

simulate_check = Checkbutton(
    home_frame,
    text='Simulation mode',
    variable=simulate_var,
    font=("Helvetica", 10)
)

port_label = Label(home_frame, text='Port:', font=("Helvetica", 10))
port_entry = Entry(home_frame, textvariable=port_var, width=7)

connect_button = Button(
    home_frame,
    text='Connect',
    command=connect_clicked,
    font=("Helvetica", 11, 'bold')
)

home_button = Button(
    home_frame,
    text='Home',
    command=home_clicked,
    font=("Helvetica", 11, 'bold')
)

home_status_label.grid(row=0, column=0, sticky='w', padx=10, pady=10)
simulate_check.grid(row=0, column=1, padx=5)
port_label.grid(row=0, column=2)
port_entry.grid(row=0, column=3, padx=(0, 10))
connect_button.grid(row=0, column=4, padx=5)
home_button.grid(row=0, column=5, sticky='e', padx=10)
home_frame.columnconfigure(0, weight=1)


# CONSOLE FRAME
console_label = Label(console_frame, text='Console Output:', font=("Helvetica", 10))
console_text = ScrolledText(console_frame, height=8, state=DISABLED, font=("Consolas", 9))
console_label.pack(anchor='w')
console_text.pack(fill=BOTH, expand=True)

class ConsoleRedirector:
    """Mirrors writes to the real stdout AND appends them into console_text.
    write() can be called from a background thread (e.g. the Arduino's
    serial reader thread, or the analysis), so the actual widget update is
    marshalled onto the main thread via root.after."""
    def __init__(self, text_widget, original_stream):
        self.text_widget = text_widget
        self.original_stream = original_stream

    def write(self, message):
        if self.original_stream is not None:   # None when run as a windowed .exe
            self.original_stream.write(message)
        if message.strip():
            root.after(0, self._append, message)

    def _append(self, message):
        self.text_widget.config(state=NORMAL)
        self.text_widget.insert(END, message if message.endswith('\n') else message + '\n')
        self.text_widget.see(END)
        self.text_widget.config(state=DISABLED)

    def flush(self):
        if self.original_stream is not None:
            self.original_stream.flush()

sys.stdout = ConsoleRedirector(console_text, sys.stdout)


# INFO FRAME
info_heading = WrappingLabel(info_frame, text='Screen Position Information', font=("Helvetica", 18), anchor='w')
info_heading.grid(row=0, column=0, columnspan=4, sticky='ew', padx=10)

instructions = WrappingLabel(
    info_frame,
    text='The below information displays the current "position" of the screen. This section also allows "presets" to be saved, allowing quick precise adjustments of the screen/s.',
    font=("Helvetica", 10),
    justify='left'
)
instructions.grid(row=1, column=0, columnspan=4, sticky='ew', padx=10)


# INFO FRAME
current_pos_title = WrappingLabel(
    info_frame,
    text='Current Position:',
    font=('Helvetica', 15),
    anchor='w'
)
current_pos_title.grid(row=2, column=0, columnspan=4, sticky='ew', padx=10, pady=(10, 0))

pos_label = Label(
    info_frame,
    text='Pos (steps):',
    font=("Helvetica", 10)
)
pos_value = Label(
    info_frame,
    text='0',
    width=10,
    relief='sunken'
)
pos_label.grid(row=3, column=0, sticky='w', padx=(10, 0))
pos_value.grid(row=3, column=1, sticky='w', padx=(10, 0))

def handle_position_change(new_position):
    root.after(0, lambda: pos_value.config(text=str(new_position)))

# INFO FRAME Presets
presets = load_presets()
selected_preset = StringVar()

def read_parameters():
    """Current Pixel size / Propagation / Wavelength as floats. Raises ValueError if a box is empty or invalid."""
    return {
        'pixel_size': float(pixel_size_var.get()),
        'propagation': float(propagation_var.get()),
        'wavelength': float(wavelength_var.get()),
    }

def save_preset(entry, presets_dic, dropdown):
    name = entry.get()
    if name:
        if name in presets_dic:
            return
        try:
            params = read_parameters()
        except ValueError:
            print("Preset not saved: pixel size, propagation and wavelength must all be valid numbers")
            return
        presets_dic[name] = {'position': arduino.position, **params}
        save_presets(presets_dic)
        dropdown['values'] = list(presets_dic.keys())
        entry.delete(0, END)

def delete_preset(preset_dic, dropdown, selected_var):
    name = selected_var.get()
    if name in preset_dic:
        del preset_dic[name]
        save_presets(preset_dic)
        dropdown['values'] = list(preset_dic.keys())
        selected_var.set('')

def load_preset(preset_dic, selected_var):
    name = selected_var.get()
    if name not in preset_dic:
        return
    saved = preset_dic[name]
    if isinstance(saved, dict):
        target = saved['position']
        pixel_size_var.set(f"{saved['pixel_size']:g}")
        propagation_var.set(f"{saved['propagation']:g}")
        wavelength_var.set(f"{saved['wavelength']:g}")
    else:
        target = saved    # older presets only stored the position
    difference = target - arduino.position
    if difference > 0:
        arduino.move_up(difference)
    elif difference < 0:
        arduino.move_down(-difference)


# Heading
presets_title = WrappingLabel(
    info_frame,
    text='Presets:',
    font=('Helvetica', 15),
    anchor='w'
)
presets_title.grid(row=4, column=0, columnspan=4, sticky='ew', padx=10, pady=(10, 0))

# Save Row
save_label = Label(
    info_frame,
    text='Preset Name:',
    font=("Helvetica", 10),
    anchor='w'
)
save_entry = Entry(
    info_frame,
    width=12,
)
save_button = Button(
    info_frame,
    text='Save',
    command=lambda: save_preset(save_entry, presets, preset_dropdown)
)
save_label.grid(row=5, column=0, sticky='w', padx=(10, 0))
save_entry.grid(row=5, column=1, sticky='ew', padx=(10, 0))
save_button.grid(row=5, column=2, columnspan=2, sticky='ew', padx=(10, 0))

# Load/Delete
load_label = Label(
    info_frame,
    text='Select Preset:',
    font=("Helvetica", 10),
    anchor='w'
)
preset_dropdown = ttk.Combobox(
    info_frame,
    textvariable=selected_preset,
    values=list(presets.keys()),
    state='readonly',
    width=12
)
load_button = Button(
    info_frame,
    text='Load',
    command=lambda: load_preset(presets, selected_preset)
)
delete_button = Button(
    info_frame,
    text='Delete',
    command=lambda: delete_preset(presets, preset_dropdown, selected_preset)
)

load_label.grid(row=6, column=0, sticky='w', padx=(10, 0))
preset_dropdown.grid(row=6, column=1, sticky='ew', padx=(10, 0))
load_button.grid(row=6, column=2, sticky='ew', padx=(10, 0), )
delete_button.grid(row=6, column=3, sticky='ew')



# OP
def validate_numeric(new_value):
    #Only allow numeric input
    return new_value == '' or new_value.isdigit()

vcmd = (root.register(validate_numeric), '%P')



#Heading and Instructions
oper_heading = WrappingLabel(oper_frame, text='Screen Position Controls', font=("Helvetica", 18), anchor='w')
oper_heading.grid(row=0, column=0, columnspan=4, sticky='ew', padx=10)

oper_details = WrappingLabel(
    oper_frame,
    text='These buttons allow the screen to be controlled in steps.',
    font=("Helvetica", 10),
    justify='left',
    anchor='w'
)
oper_details.grid(row=1, column=0, columnspan=4, sticky='ew', padx=10)



# Move Up Controls
def move_up_clicked():
    value = up_entry.get()
    if value:
        arduino.move_up(int(value))

up_label = Label(
    oper_frame,
    text='Step amount:',
    font=("Helvetica", 10),
    anchor='w'
)
up_entry = Entry(
    oper_frame,
    width=10,
    validate='key',
    validatecommand=vcmd
)
up_button = Button(
    oper_frame,
    text='Move Up',
    command=move_up_clicked
)

up_label.grid(row=2, column=0, sticky='w', padx=(10, 0))
up_entry.grid(row=2, column=1, sticky='ew', padx=(10, 0), pady=(0, 10))
up_button.grid(row=2, column=2, columnspan=2, sticky='ew', padx=(10), pady=(0, 10))




#Move Down Controls
def move_down_clicked():
    value = down_entry.get()
    if value:
        arduino.move_down(int(value))

down_label = Label(
    oper_frame,
    text='Step amount:',
    font=("Helvetica", 10),
    anchor='w'
)
down_entry = Entry(
    oper_frame,
    width=10,
    validate='key',
    validatecommand=vcmd
)
down_button = Button(
    oper_frame,
    text='Move Down',
    command=move_down_clicked
)
down_label.grid(row=3, column=0, sticky='w', padx=(10, 0))
down_entry.grid(row=3, column=1, sticky='ew', padx=(10, 0))
down_button.grid(row=3, column=2, columnspan=2, sticky='ew', padx=(10))


# Switch Screen Control
switch_label = Label(
    oper_frame,
    text='Switch Screen:',
    font=("Helvetica", 10)
)

switch_button = Button(
    oper_frame,
    text='Switch',
    command=lambda: arduino.switch_screen()
)
switch_label.grid(row=4, column=0, sticky='w', padx=(10, 0), pady=(30, 0))
switch_button.grid(row=4, column=2, columnspan=2, sticky='ew', padx=(10), pady=(30, 0))


# SHARED HELPERS (file / folder pickers)
def browse_file(var):
    path = filedialog.askopenfilename(
        title='Select image file',
        filetypes=[('Images', '*.tif *.tiff *.btf'), ('All files', '*.*')]
    )
    if path:
        var.set(path)

def browse_folder(var):
    path = filedialog.askdirectory(title='Select output folder')
    if path:
        var.set(path)

def add_path_row(parent, row, label_text, var, command):
    """Label | read-only path box | Browse button."""
    Label(parent, text=label_text, font=("Helvetica", 10)).grid(row=row, column=0, sticky='w', padx=5, pady=3)
    Entry(parent, textvariable=var, state='readonly').grid(row=row, column=1, sticky='ew', padx=5, pady=3)
    Button(parent, text='Browse...', command=command).grid(row=row, column=2, padx=5, pady=3)


# BACKGROUND RUNS (the analysis runs on its own thread so the window stays responsive)
def run_in_background(job, **kwargs):
    run_button.config(state=DISABLED)
    scan_button.config(state=DISABLED)

    def target():
        try:
            job(**kwargs)
        except ValueError as e:
            print("Error:", e)
        except Exception:
            print(traceback.format_exc())
        root.after(0, jobs_finished)

    threading.Thread(target=target, daemon=True).start()

def jobs_finished():
    run_button.config(state=NORMAL)
    scan_button.config(state=NORMAL)

def read_inputs():
    if not (reference_var.get() and sample_var.get() and dark_output_var.get()):
        print("Choose the reference image, sample image and darkfield output folder first")
        return None
    try:
        return {
            'reference_image': reference_var.get(),
            'sample_image': sample_var.get(),
            'save_dir': dark_output_var.get(),
            'pixel_size': float(pixel_size_var.get()),
            'gamma': float(gamma_var.get()),
            'prop': float(propagation_var.get()),
            'wavelength': float(wavelength_var.get()),
            'signal_region': tuple(int(v.get()) for v in signal_vars),
            'air_region': tuple(int(v.get()) for v in air_vars),
        }
    except ValueError:
        print("Pixel size, propagation, wavelength, gamma and the region boxes must all be filled in with numbers")
        return None

def run_umpa_clicked():
    if not (reference_var.get() and sample_var.get() and dark_output_var.get()):
        print("Choose the reference image, sample image and darkfield output folder first")
        return
    try:
        window = int(umpa_window_var.get())
        step = int(umpa_step_var.get())
        max_shift = int(umpa_shift_var.get())
    except ValueError:
        print("UMPA window, step and max shift must be whole numbers")
        return
    if window < 1 or step < 1 or max_shift < 1:
        print("UMPA window, step and max shift must all be at least 1")
        return
    run_in_background(
        run_umpa.run,
        reference_image=reference_var.get(),
        sample_image=sample_var.get(),
        save_dir=dark_output_var.get(),
        window=window,
        step=step,
        max_shift=max_shift,
    )

def run_clicked():
    method = method_var.get()
    if method == 'UMPA':
        run_umpa_clicked()
        return
    if method != 'Fokker-Planck':
        print(method + " has not been added yet")
        return
    inputs = read_inputs()
    if inputs:
        run_in_background(run_single_pair.run, **inputs)

def scan_clicked():
    inputs = read_inputs()
    if not inputs:
        return
    try:
        low = float(scan_from_var.get())
        high = float(scan_to_var.get())
        steps = int(float(scan_steps_var.get()))
    except ValueError:
        print("Gamma scan From, To and Steps must be numbers")
        return
    if low <= 0 or high <= 0 or steps < 1:
        print("Gamma scan From and To must be above zero, with at least 1 step")
        return
    del inputs['gamma'], inputs['signal_region']
    run_in_background(run_single_pair.gamma_scan, gamma_values=np.geomspace(low, high, steps), **inputs)


# IMAGE INPUTS FRAME (left)
input_frame.columnconfigure(1, weight=1)

reference_var = StringVar()
sample_var = StringVar()
method_var = StringVar(value='Fokker-Planck')
dark_output_var = StringVar()

add_path_row(input_frame, 0, 'Reference image:', reference_var, lambda: browse_file(reference_var))
add_path_row(input_frame, 1, 'Sample image:', sample_var, lambda: browse_file(sample_var))

Label(input_frame, text='Method:', font=("Helvetica", 10)).grid(row=2, column=0, sticky='w', padx=5, pady=3)
method_dropdown = ttk.Combobox(
    input_frame,
    textvariable=method_var,
    values=['Fokker-Planck', 'UMPA'],
    state='readonly'
)
method_dropdown.grid(row=2, column=1, sticky='ew', padx=5, pady=3)

add_path_row(input_frame, 3, 'Darkfield output:', dark_output_var, lambda: browse_folder(dark_output_var))

run_button = Button(input_frame, text='Run Darkfield', command=run_clicked)
run_button.grid(row=4, column=0, columnspan=3, sticky='ew', padx=5, pady=5)


# ANALYSIS FRAME (right)
analysis_frame.columnconfigure(1, weight=1)

analysis_var = StringVar()
analysis_output_var = StringVar()

Label(analysis_frame, text='Analysis:', font=("Helvetica", 10)).grid(row=0, column=0, sticky='w', padx=5, pady=3)
analysis_dropdown = ttk.Combobox(
    analysis_frame,
    textvariable=analysis_var,
    values=['SNR', 'CNR'],
    state='readonly'
)
analysis_dropdown.grid(row=0, column=1, sticky='ew', padx=5, pady=3)

add_path_row(analysis_frame, 1, 'Analysis output:', analysis_output_var, lambda: browse_folder(analysis_output_var))

# Experimental parameters (numbers only; scientific notation such as 4.9594e-5 is okay)
def validate_number(new_value):
    return all(ch in '0123456789.eE+-' for ch in new_value)

vcmd_number = (root.register(validate_number), '%P')

pixel_size_var = StringVar(value='194')
propagation_var = StringVar(value='1.55e6')
wavelength_var = StringVar(value='4.9594e-5')
gamma_var = StringVar(value='720')

def add_number_row(parent, row, label_text, var):
    Label(parent, text=label_text, font=("Helvetica", 10)).grid(row=row, column=0, sticky='w', padx=5, pady=3)
    entry = Entry(parent, textvariable=var, validate='key', validatecommand=vcmd_number)
    entry.grid(row=row, column=1, columnspan=2, sticky='ew', padx=5, pady=3)
    return entry

add_number_row(analysis_frame, 2, 'Pixel size (µm):', pixel_size_var)
add_number_row(analysis_frame, 3, 'Propagation (µm):', propagation_var)
add_number_row(analysis_frame, 4, 'Wavelength (µm):', wavelength_var)
gamma_entry = add_number_row(analysis_frame, 5, 'Gamma (δ/β):', gamma_var)


# REGION FRAME (left) - the air patch (no specimen) and the signal patch (inside the specimen)
air_vars = [StringVar(value=str(v)) for v in (400, 600, 0, 80)]
signal_vars = [StringVar(value=str(v)) for v in (600, 650, 600, 650)]

for column, heading in enumerate(['row from', 'row to', 'col from', 'col to']):
    Label(region_frame, text=heading, font=("Helvetica", 9)).grid(row=0, column=column + 1)

def add_region_row(parent, row, label_text, variables):
    Label(parent, text=label_text, font=("Helvetica", 10)).grid(row=row, column=0, sticky='w', padx=5, pady=3)
    for column, var in enumerate(variables):
        Entry(parent, textvariable=var, width=7, validate='key', validatecommand=vcmd).grid(
            row=row, column=column + 1, padx=2, pady=3)

add_region_row(region_frame, 1, 'Air (no specimen):', air_vars)
add_region_row(region_frame, 2, 'Signal (in specimen):', signal_vars)

def view_regions_clicked():
    if not (reference_var.get() and sample_var.get()):
        print("Choose the reference and sample images first")
        return
    try:
        ratio = run_single_pair.load_ratio(reference_var.get(), sample_var.get())
    except AttributeError:
        print("The run_single_pair.py being used is out of date (it has no load_ratio): "
              + str(run_single_pair.__file__))
        return
    except Exception as e:
        print("Could not load images:", e)
        return
    open_region_viewer(root, ratio, air_vars, signal_vars)

view_button = Button(region_frame, text='Show regions on image', command=view_regions_clicked)
view_button.grid(row=3, column=0, columnspan=5, sticky='ew', padx=5, pady=5)


# GAMMA SCAN FRAME (right)
scan_frame.columnconfigure(1, weight=1)

scan_from_var = StringVar(value='100')
scan_to_var = StringVar(value='10000')
scan_steps_var = StringVar(value='8')

add_number_row(scan_frame, 0, 'From:', scan_from_var)
add_number_row(scan_frame, 1, 'To:', scan_to_var)
add_number_row(scan_frame, 2, 'Steps:', scan_steps_var)

scan_button = Button(scan_frame, text='Run Gamma Scan', command=scan_clicked)
scan_button.grid(row=3, column=0, columnspan=3, sticky='ew', padx=5, pady=5)

# UMPA SETTINGS FRAME (right) - shown in place of the Gamma Scan frame when the method is UMPA
umpa_frame = LabelFrame(root, text='UMPA Settings')
umpa_frame.columnconfigure(1, weight=1)

umpa_window_var = StringVar(value='2')
umpa_step_var = StringVar(value='4')
umpa_shift_var = StringVar(value='4')

def add_int_row(parent, row, label_text, var):
    Label(parent, text=label_text, font=("Helvetica", 10)).grid(row=row, column=0, sticky='w', padx=5, pady=3)
    Entry(parent, textvariable=var, validate='key', validatecommand=vcmd).grid(
        row=row, column=1, sticky='ew', padx=5, pady=3)

add_int_row(umpa_frame, 0, 'Window half-width (px):', umpa_window_var)
add_int_row(umpa_frame, 1, 'Step (px):', umpa_step_var)
add_int_row(umpa_frame, 2, 'Max shift (px):', umpa_shift_var)
WrappingLabel(
    umpa_frame,
    text='Gamma and the regions are not used by UMPA.',
    font=("Helvetica", 9),
    justify='left',
    anchor='w'
).grid(row=3, column=0, columnspan=2, sticky='ew', padx=5, pady=3)

def on_method_changed(event=None):
    if method_var.get() == 'UMPA':
        scan_frame.grid_remove()
        umpa_frame.grid(row=3, column=1, sticky='nsew', padx=10, pady=5)
        gamma_entry.config(state=DISABLED)
    else:
        umpa_frame.grid_remove()
        scan_frame.grid()
        gamma_entry.config(state=NORMAL)

method_dropdown.bind('<<ComboboxSelected>>', on_method_changed)


# disable every screen control until the motor has homed
gated_widgets = [
    up_entry, up_button,
    down_entry, down_button,
    switch_button,
    save_entry, save_button,
    preset_dropdown, load_button, delete_button,
]

def set_controls_enabled(enabled):
    state = NORMAL if enabled else DISABLED
    for widget in gated_widgets:
        # ttk.Combobox uses 'readonly' rather than 'normal' when enabled
        if widget is preset_dropdown:
            widget.config(state='readonly' if enabled else DISABLED)
        else:
            widget.config(state=state)

set_controls_enabled(False)

root.mainloop()