from pathlib import Path
import tempfile
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from disc import Disc

def main():
    root = tk.Tk()
    root.title('Fantom-X Sample Converter')
    root.resizable(False,False)
    panel = ttk.Frame(root)
    panel.pack(fill='both', expand=True)
    status = tk.StringVar(value='Open an S-700 series CD image to select samples for WAV export.')
    box = ttk.Treeview(panel,columns=('Index','Volume ID','Name'),show='headings',selectmode='extended')
    for col,width in [('Index',48),('Volume ID',74),('Name',160)]:
        box.heading(col,text=col)
        box.column(col,width=width,stretch=col=='Name')
    model = None
    mode = ttk.Combobox(panel,values=('Samples to WAV','Patches and multisamples to SVD','Rhythm sets to SVD'),state='readonly')
    mode.current(0)
    mode.pack(fill='x',pady=3)
    def display(event=None):
        box.delete(*box.get_children())
        if model is None:
            return
        rows = model.samples if mode.current()==0 else model.patches()
        for idx,title,*_ in rows:
            box.insert('', 'end',values=(idx+1,'',title))
        status.set(f'{model.path.name} · {len(rows)} entries')
    mode.bind('<<ComboboxSelected>>',display)
    def load():
        nonlocal model
        name = filedialog.askopenfilename(filetypes=[('Disc images','*.bin *.img *.iso *.s7x'),('All files','*')])
        if not name:
            return
        model = Disc(name)
        dtype.configure(state='readonly')
        for button in buttons.values():button.state(['!disabled'])
        convert_button.state(['!disabled'])
        drive.set(Path(name).name)
        display()
    def export(all_samples):
        if model is None:
            return
        selected = range(len(box.get_children())) if all_samples else [box.index(item) for item in box.selection()]
        if not selected:
            return
        dest = filedialog.askdirectory(title='Choose parent folder for extracted samples')
        if not dest:
            return
        with tempfile.TemporaryDirectory(dir=dest) as staging:
            temp = Path(staging)/'audio'
            if mode.current():
                patches=model.patches()
                model.convert([patches[i] for i in selected],temp,mode.current()==2)
                target=Path(dest)/(model.path.stem+' import')
            else:
                temp.mkdir()
                for i, index in enumerate(selected,1):
                    model.export(model.samples[index],temp)
                    status.set(f'Extracting {i} of {len(selected)}')
                    root.update_idletasks()
                target = Path(dest)/(model.path.stem+' WAV')
            if target.exists():
                raise FileExistsError(f'Output already exists: {target}')
            temp.rename(target)
        status.set(f'Exported {len(selected)} entries to {target}')
        if mode.current():
            show_counts(target/'IMPORT.SVD',4099,'Convert Result')
    root.report_callback_exception = lambda kind, error, tb: messagebox.showerror('Sample Converter',str(error))
    def show_counts(path,resource,title):
        from svd import directory
        entries=directory(path.read_bytes())
        counts={tag:count for tag,_,count,_ in entries}
        win=tk.Toplevel(root)
        win.title(title)
        win.transient(root)
        frame=ttk.Frame(win)
        frame.pack()
        widgets={1:ttk.Button(frame,text='OK',command=win.destroy)}
        for id,tag in [(4111,b'PATa'),(4112,b'RHYa'),(4109,b'MLSa')]:
            widgets[id]=ttk.Label(frame,text=str(counts.get(tag,0)),anchor='e')
        if resource==4103:
            info=tk.Text(frame,wrap='word')
            info.insert('end',path.name+'\n'+'\n'.join(f'{tag.decode()}: {count} × {width} bytes' for tag,_,count,width in entries))
            info.configure(state='disabled')
            widgets[4113]=info
        dialog(frame,resource,widgets)
        win.bind('<Return>',lambda event:win.destroy())
        win.bind('<Escape>',lambda event:win.destroy())
        win.grab_set()
    def inspect():
        name=filedialog.askopenfilename(filetypes=[('Fantom SVD','*.svd')])
        if name:show_counts(Path(name),4103,'SVD Information')
    from native_layout import dialog,menus
    mode.pack_forget()
    drive=ttk.Combobox(panel,state='readonly',values=['Open image…'])
    drive.set('')
    drive.bind('<<ComboboxSelected>>',lambda e:load())
    method=tk.IntVar(value=0)
    dtype=ttk.Combobox(panel,state='readonly',values=['Patch','Sample'])
    dtype.current(0)
    def sync(event=None):
        mode.current(0 if dtype.current()==1 else (2 if method.get()==2 else 1))
        display()
    dtype.bind('<<ComboboxSelected>>',sync)
    sync()
    def convert():
        if model is None:load()
        if model is not None:export(not bool(box.selection()))
    buttons={4097+i:ttk.Radiobutton(panel,text=t,value=i,variable=method,command=sync) for i,t in enumerate(('Auto','Patch','Rhythm'))}
    convert_button=ttk.Button(panel,text='Convert',command=convert,state='disabled')
    dtype.configure(state='disabled')
    for button in buttons.values():button.state(['disabled'])
    dialog(panel,4098,{**buttons,4100:drive,4101:dtype,4108:box,4096:convert_button,1:ttk.Button(panel,text='Exit',command=root.destroy)})
    menus(root,'Fantom-XSampleConverter4096',{'Convert...':convert,'SVD Information...':inspect,'Exit':root.destroy})
    root.mainloop()

if __name__ == '__main__':
    import sys
    if '--self-test' in sys.argv:
        from test_suite import check
        check()
        sys.exit(0)
    main()
