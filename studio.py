import gzip
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import mido
import fans
from librarian_midi import transfer_indices, received_record, user_sections,record_messages,import_user_messages,temporary_sections
from fxl import Bank, KINDS, first_name, record_blocks, make_record, initial_bank, sound_name, memo_fields, edit_memo
from protocol import digits, encode, number, packet, split_dump, memory_packets

ROOT = Path(__file__).resolve().parent

def save_bytes(path, data):
    path = Path(path)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        temp = Path(f.name)
    try:
        temp.write_bytes(data)
        os.replace(temp,path)
    finally:
        temp.unlink(missing_ok=True)

def save_as(data, ext):
    path = filedialog.asksaveasfilename(defaultextension=ext,filetypes=[(ext.upper()[1:]+' files','*'+ext)])
    if path:
        save_bytes(path,data)

def button(parent,label,action):
    ttk.Button(parent,text=label,command=action).pack(side='left',padx=(0,5),pady=3)

def row(parent):
    f = ttk.Frame(parent)
    f.pack(fill='x',pady=2)
    return f

def combo(parent,label,values):
    f = row(parent)
    ttk.Label(f,text=label,width=15).pack(side='left')
    w = ttk.Combobox(f,values=tuple(values),state='readonly')
    w.pack(side='left',fill='x',expand=True)
    if w['values']:
        w.current(0)
    return w

class TransferProgress:
    def __init__(self, parent, title, total, cancel):
        self.total = total
        self.window = window = tk.Toplevel(parent)
        window.withdraw()
        window.title('Fantom-X Librarian')
        window.transient(parent)
        window.resizable(False, False)
        body = ttk.Frame(window, padding=16)
        body.pack()
        self.label = ttk.Label(body, text=title, anchor='w')
        self.label.grid(row=0, column=0, sticky='w')
        self.percent = ttk.Label(body, text='0%', width=6, anchor='e')
        self.percent.grid(row=0, column=1)
        self.bar = ttk.Progressbar(body, length=360, maximum=total)
        self.bar.grid(row=1, column=0, columnspan=2, pady=10)
        self.button = ttk.Button(body, text='Cancel', command=cancel)
        self.button.grid(row=2, column=0, columnspan=2)
        window.protocol('WM_DELETE_WINDOW', self.button.invoke)
        window.bind('<Escape>', lambda event: self.button.invoke())
        window.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width()-window.winfo_reqwidth())//2
        y = parent.winfo_rooty() + (parent.winfo_height()-window.winfo_reqheight())//2
        window.geometry(f'+{max(0,x)}+{max(0,y)}')
        window.deiconify()
        window.lift()
        window.grab_set()
        self.button.focus_set()

    def update(self, count):
        self.bar.configure(value=count)
        self.percent.configure(text=f'{100*count//self.total}%')

    def finishing(self):
        self.label.configure(text='Finishing current slot…')
        self.button.state(['disabled'])

    def close(self):
        self.window.grab_release()
        self.window.destroy()


def midi_settings_path():
    if sys.platform == 'darwin':
        folder = Path.home() / 'Library' / 'Application Support'
    elif sys.platform == 'win32':
        folder = Path(os.environ.get('APPDATA') or Path.home() / 'AppData' / 'Roaming')
    else:
        folder = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
    return folder / 'Fantom-X' / 'midi.json'


PREVIEW_KINDS = (0, 2)  # Patch and Rhythm Set


class Midi:
    def __init__(self,root,parent,status,librarian_mode=False):
        self.root,self.status = root,status
        self.input = self.output = None
        self.preview_owner = None
        self.preview_timer = None
        self.preview_target = None
        self.listen = None
        self.instrument = None
        if librarian_mode:
            self.instrument = combo(parent,'Model',('Fantom-XR','Fantom-X keyboard'))
            self.instrument.bind('<<ComboboxSelected>>', self.save_settings)
        self.device = combo(parent,'Device ID',range(17,33))
        self.source = combo(parent,'MIDI input',[])
        self.dest = combo(parent,'MIDI output',[])
        self.settings_path = midi_settings_path()
        self.preferred = ('', '')
        self.setup = parent.winfo_toplevel()
        self.notice = tk.StringVar(master=root)
        ttk.Label(parent, textvariable=self.notice, wraplength=400).pack(fill='x', padx=6, pady=4)
        actions = row(parent)
        button(actions,'Refresh ports',self.refresh)
        if self.setup is not root:
            button(actions,'OK',self.setup.withdraw)
        for selector in (self.device, self.source, self.dest):
            selector.bind('<<ComboboxSelected>>', self.save_settings)
        root.after(100, self.restore_settings)

    def read_settings(self):
        try:
            settings = json.loads(self.settings_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return {}
        return settings if isinstance(settings,dict) else {}

    def update_settings(self, **changes):
        settings = self.read_settings()
        settings.update(changes)
        self.settings_path.parent.mkdir(parents=True,exist_ok=True)
        save_bytes(self.settings_path,json.dumps(settings,indent=2).encode('utf-8'))

    def restore_settings(self):
        settings = self.read_settings()
        if self.instrument is not None and settings.get('model') in ('Fantom-XR','Fantom-X keyboard'):
            self.instrument.set(settings['model'])
        if hasattr(self,'on_model_change'):self.on_model_change()
        device = settings.get('device_id',17)
        valid_id=type(device) is int and 17 <= device <= 32
        self.device.set(str(device if valid_id else 17))
        self.preferred = tuple(settings.get(key) if isinstance(settings.get(key),str) else ''
                               for key in ('input','output'))
        self.refresh()
        if not valid_id:
            self.notice.set('Invalid saved MIDI device ID. Please select an ID from 17 to 32.')
        if self.notice.get() and self.setup is not self.root:
            self.setup.deiconify()
            self.setup.lift()

    def save_settings(self,event):
        if event.widget is self.instrument and hasattr(self,'on_model_change'):self.on_model_change()
        ports = list(self.preferred)
        for index,selector in enumerate((self.source,self.dest)):
            if event.widget is selector:
                ports[index] = selector.get()
        self.preferred = tuple(ports)
        settings = dict(device_id=int(self.device.get()),input=ports[0],output=ports[1])
        try:
            if self.instrument is not None:
                settings['model'] = self.instrument.get()
            self.update_settings(**settings)
        except OSError as error:
            self.notice.set(f'Could not save MIDI settings. {error}')
            return
        self.update_notice()
        self.status.set(self.notice.get() or 'MIDI settings saved.')

    def update_notice(self):
        missing = [f'{label}: {name}' for label,name,selector in
                   zip(('Input','Output'),self.preferred,(self.source,self.dest))
                   if name and not selector.get()]
        if missing:
            self.notice.set('Previous MIDI interface not found. Reconnect and refresh, or choose another interface.\n' +
                            '\n'.join(missing))
        elif not all(self.preferred):
            self.notice.set('Please configure your MIDI input, output and device ID before using MIDI.')
        else:
            self.notice.set('')

    def stop_preview(self, owner=None, manual=False):
        if owner is not None and self.preview_owner is not owner:
            return
        if self.preview_timer is not None:
            self.status.set('Preview cancelled.')
            self.root.after_cancel(self.preview_timer)
            self.preview_timer = None
        target = self.preview_target
        if target is None and manual:
            target = (self.connect(), int(self.device.get()))
        if target is not None:
            output, device = target
            message = packet(device, number(bytes.fromhex('0f 00 20 00')), bytes([0]))
            output.send(mido.Message.from_bytes(message))
            self.status.set('Preview stopped.')
        self.preview_target = None
        self.preview_owner = None

    def audition(self, owner, messages, play, kind):
        if play and kind not in PREVIEW_KINDS:
            return
        if getattr(self,'reading',False) or getattr(self,'writing',False):
            raise ValueError('A transfer is already in progress')
        self.stop_preview(manual=play)
        output = self.connect()
        device = int(self.device.get())
        self.preview_owner = owner
        name = 'Rhythm Set' if kind == 2 else KINDS[kind]

        def send(msg):
            output.send(mido.Message.from_bytes(msg))

        def start_phrase():
            self.preview_timer = None
            send(packet(device, number(bytes.fromhex('0f 00 20 00')), bytes([1])))
            self.preview_target = (output, device)
            self.status.set(f'Previewing {name}.')

        def load_block(index):
            self.preview_timer = None
            if index == len(messages):
                if play:
                    self.status.set(f'Starting {name} preview…')
                    self.preview_timer = self.root.after(1000, start_phrase)
                else:
                    self.preview_owner = None
                    self.status.set('Loaded sound into temporary edit buffer.')
                return
            msg = messages[index]
            send(msg)
            self.status.set(f'Loading {name} · {(index+1)*100//len(messages)}%')
            self.preview_timer = self.root.after(25+len(msg)//3, load_block, index+1)

        def select_bank():
            self.preview_timer = None
            # The original Librarian selects the keyboard part before sending its temporary data.
            bank = 0x56 if kind == 2 else 0x57
            send(packet(device, number(bytes.fromhex('01 00 00 04')), bytes([bank,0,0])))
            self.preview_timer = self.root.after(150, load_block, 0)

        if play:
            self.status.set(f'Preparing {name} preview…')
            send(packet(device, number(bytes.fromhex('01 00 00 00')), bytes([0])))
            self.preview_timer = self.root.after(150, select_bank)
        else:
            load_block(0)

    def show_devices(self):
        window = self.source.winfo_toplevel()
        window.deiconify()
        window.lift()
        self.refresh()

    def refresh(self):
        try:
            available = (mido.get_input_names(),mido.get_output_names())
        except Exception as error:
            for selector in (self.source,self.dest):
                selector.configure(values=())
                selector.set('')
            self.notice.set(f'Could not list MIDI devices. Check the connection and refresh. {error}')
            self.status.set(self.notice.get())
            return
        for selector,names,preferred in zip((self.source,self.dest),available,self.preferred):
            selector.configure(values=names)
            selector.set(preferred if preferred in names else '')
        self.update_notice()
        self.status.set(self.notice.get() or 'MIDI port list refreshed.')

    def connect(self,receive=False):
        selector = self.source if receive else self.dest
        name = selector.get()
        if not name:
            self.refresh()
            name = selector.get()
        if not name:
            raise ValueError('Choose a connected MIDI input.' if receive else 'Choose a connected MIDI output.')
        attr = 'input' if receive else 'output'
        stream = getattr(self,attr)
        if stream and (stream.closed or stream.name != name):
            if not receive:
                self.stop_preview()
            stream.close()
            setattr(self,attr,None)
            stream = None
        if not stream:
            stream = (mido.open_input if receive else mido.open_output)(name)
            setattr(self,attr,stream)
        return stream

    def send(self,p):
        self.connect().send(mido.Message.from_bytes(p))

    def read_blocks(self,sections,done,parent=None,title='Reading',on_block=None):
        if getattr(self,'reading',False) or getattr(self,'writing',False):
            raise ValueError('A transfer is already in progress')
        self.connect(True)
        self.connect()
        device=int(self.device.get())
        previous=self.listen
        queue=iter(sections)
        collected=[]
        progress = None
        timer = None
        active = True
        last_read = None
        def stop(reason):
            nonlocal active
            if not active:
                return
            active = False
            if timer is not None:
                self.root.after_cancel(timer)
            self.abort_read = None
            if progress:
                progress.close()
            self.reading=False
            self.listen=previous
            if last_read:
                reason += f" {last_read}"
            self.status.set(reason)
        def advance():
            nonlocal timer
            if not active:
                return
            section=next(queue,None)
            if section is None:
                stop('Read complete.')
                if done:
                    done(collected)
                return
            address,_,size=section
            raw={}
            def accept(msg):
                nonlocal timer,last_read
                if msg[:6]!=bytes([240,65,device-1,0,107,18]):
                    return
                parsed=split_dump(msg)[0]
                base=number(parsed[6:10])
                for i,value in enumerate(parsed[10:-2]):
                    pos=base+i-address
                    if 0<=pos<size:
                        raw[pos]=value
                if len(raw)==size:
                    collected.append(bytes(raw[i] for i in range(size)))
                    self.listen=None
                    self.root.after_cancel(timer)
                    if on_block:
                        detail = on_block(collected)
                        if detail:
                            last_read = detail
                            progress.label.configure(text=detail)
                    if progress:
                        progress.update(len(collected))
                    timer = self.root.after(25,advance)
            self.listen=accept
            if not progress:
                self.status.set('Reading '+digits(address,4).hex(' ').upper())
            try:
                self.send(packet(device,address,digits(size,4),True))
            except Exception:
                stop('MIDI request failed.')
                raise
            def timeout():
                if self.listen is accept:
                    stop(f'Read timed out at {digits(address,4).hex().upper()} ({len(raw)}/{size} bytes).')
            timer = self.root.after(4000,timeout)
        if parent is not None:
            progress = TransferProgress(parent,title,len(sections),lambda:stop('Read cancelled.'))
            self.status.set(title)
        self.reading = True
        self.abort_read = stop
        advance()

    def write_slots(self, parent, title, batches, labels, checks):
        """Run one Librarian session, then compare the USER blocks with the source."""
        if getattr(self,'reading',False) or getattr(self,'writing',False):
            raise ValueError('A transfer is already in progress')
        self.stop_preview()
        self.connect(True)
        output = self.connect()
        device = int(self.device.get())
        previous = self.listen
        total = sum(map(len,batches)) + sum(map(len,checks))
        # Original Librarian's write-session controls (separate from USER data).
        mode = number(bytes.fromhex('0f 00 7f 00'))
        ready = mode+1
        commit = number(bytes.fromhex('0f 00 10 01'))
        entered = cancelled = False
        timer = None
        completed = count = 0
        detail = 'Checking Librarian mode'

        def cancel():
            nonlocal cancelled
            cancelled = True
            progress.finishing()

        def show(text):
            nonlocal detail
            detail = text
            progress.label.configure(text=text)
            self.status.set(text)

        def send(msg):
            output.send(mido.Message.from_bytes(msg))

        def session():
            nonlocal entered, completed, count
            show('Checking Librarian mode…')
            state = yield (mode,1)
            if cancelled:
                return 'Cancelled before writing.'
            if state == b'\x01':
                raise ValueError('Librarian mode is busy. Close Sample Edit and try again.')
            send(packet(device,mode,b'\x01'))
            entered = True
            show('Waiting for the Fantom to be ready…')
            # Roland's 415640 initialises status to -1 and loops only on
            # explicit zero. Some units enter PC mode without replying here.
            busy = False
            misses = 0
            for _ in range(80):
                yield 100
                if cancelled:
                    return 'Cancelled before writing.'
                reply = yield (ready,1)
                if cancelled:
                    return 'Cancelled before writing.'
                if reply is None:
                    misses += 1
                    if misses < 3:
                        continue
                    if busy:
                        raise TimeoutError('The Fantom stopped responding while busy.')
                    break
                if reply != bytes([0]):
                    break
                busy = True
                misses = 0
            else:
                raise TimeoutError('The Fantom did not become ready.')
            for n,batch in enumerate(batches):
                if cancelled:
                    break
                show(f'Writing {n+1}/{len(batches)} · {labels[n]}')
                for msg in batch:
                    send(msg)
                    yield 25 + len(msg)//3
                    count += 1
                    progress.update(count)
                completed += 1
            if not completed:
                return 'Cancelled before writing.'
            show(f'Finishing {completed} slot(s)…')
            send(packet(device,commit,b'\x01'))
            yield 100
            send(packet(device,mode,b'\x00'))
            entered = False
            yield 500
            if cancelled:
                return f'Cancelled. Sent {completed} slot(s), not verified.'
            for n in range(completed):
                verifying = f'Verifying {n+1}/{completed} · {labels[n]}'
                show(verifying)
                for address,expected in checks[n]:
                    # A USER block may briefly return its pre-write value.
                    # Re-request that block only. Never replay the write.
                    for attempt,delay in enumerate((0,250,750,1500)):
                        if delay and not cancelled:
                            show(f'Rechecking {labels[n]} · {attempt}/3')
                            yield delay
                        if cancelled:
                            return f'Sent {completed} slot(s). Verification stopped after {n}.'
                        received = yield (address,len(expected))
                        if received == expected:
                            if attempt:
                                show(verifying)
                            break
                    else:
                        offset = next(i for i,v in enumerate(expected) if v != received[i])
                        location = digits(address+offset,4).hex(' ')
                        raise ValueError(f'Read-back still differs after 4 reads at {location}. '
                                         f'Expected {expected[offset]:02X}, received {received[offset]:02X}.')
                    count += 1
                    progress.update(count)
            return f'Wrote and verified {completed} slot(s). Last: {labels[completed-1]}'

        def finish(reason,failed=False):
            if not self.writing:
                return
            self.writing = False
            self.abort_write = None
            self.listen = previous
            if timer is not None:
                self.root.after_cancel(timer)
            if entered:
                try:
                    send(packet(device,mode,b'\x00'))
                except Exception:
                    reason += ' Could not exit Librarian mode.'
            progress.close()
            self.status.set(reason)
            if failed:
                messagebox.showerror('Write not verified',reason,parent=parent)

        def fail(error):
            finish(f'{detail}\n{error}\n{completed} complete slot(s) sent. Check MIDI ports, '
                   'device ID and Librarian mode. Read back before retrying.',True)

        def advance(reply=None):
            nonlocal timer
            try:
                step = sequence.send(reply)
                if isinstance(step,int):
                    timer = self.root.after(step,advance)
                    return
                address,size = step
                raw = {}
                def accept(msg):
                    if msg[:6]!=bytes([240,65,device-1,0,107,18]):
                        return
                    data = split_dump(msg)[0]
                    start = number(data[6:10])-address
                    for i,value in enumerate(data[10:-2],start):
                        if 0<=i<size:
                            raw[i]=value
                    if len(raw)==size:
                        nonlocal timer
                        self.listen = None
                        self.root.after_cancel(timer)
                        result = bytes(raw[i] for i in range(size))
                        timer = self.root.after(25,lambda:advance(result))
                self.listen = accept
                def timeout():
                    if self.listen is not accept:
                        return
                    self.listen = None
                    if address == ready:
                        advance(None)
                    else:
                        fail('Timeout at '+digits(address,4).hex(' '))
                timer = self.root.after(750 if address == ready else 4000,timeout)
                send(packet(device,address,digits(size,4),True))
            except StopIteration as end:
                finish(end.value)
            except Exception as error:
                fail(error)

        sequence = session()
        progress = TransferProgress(parent,title,total,cancel)
        self.writing = True
        self.abort_write = fail
        advance()

    def poll(self):
        try:
            if self.input:
                for msg in self.input.iter_pending():
                    if self.listen and msg.type=='sysex':
                        self.listen(bytes(msg.bytes()))
        except Exception as e:
            if getattr(self,'abort_write',None):
                self.abort_write(e)
            elif getattr(self,'abort_read',None):
                self.abort_read(f'Read failed. {e}')
            else:
                self.status.set(str(e))
        self.root.after(25,self.poll)

def editor(parent, midi, model, status):
    groups = model['groups']
    paths = list(groups)
    buffer = combo(parent,'Edit buffer',dict.fromkeys(p.split('/')[0] for p in paths))
    section = combo(parent,'Section',[])
    param = combo(parent,'Parameter',[])
    prompt = tk.StringVar()
    ttk.Label(parent,textvariable=prompt).pack(anchor='w')
    entry = ttk.Entry(parent)
    entry.pack(fill='x')
    memory = {}
    pending = None
    def current():
        path = buffer.get()+'/'+section.get()
        base,kind,_ = groups[path]
        field = model['blocks'][kind][param.get()]
        return base+field[0],field
    def show(event=None):
        address,field = current()
        _,width,bits,lo,hi = field
        prompt.set(('Raw value %d to %d'%(lo,hi) if bits else f'Name, up to {width} characters')
                   +'   ·   '+digits(address,4).hex(' ').upper())
        entry.delete(0,'end')
        if all(address+i in memory for i in range(width)):
            raw=bytes(memory[address+i] for i in range(width))
            entry.insert(0,number(raw,bits) if bits else raw.decode('ascii').rstrip())
    def change_section(event=None):
        group = groups[buffer.get()+'/'+section.get()][1]
        param.configure(values=list(model['blocks'][group]))
        param.current(0)
        show()
    def change_buffer(event=None):
        section.configure(values=[p.split('/',1)[1] for p in paths if p.startswith(buffer.get()+'/')])
        section.current(0)
        change_section()
    buffer.bind('<<ComboboxSelected>>',change_buffer)
    section.bind('<<ComboboxSelected>>',change_section)
    param.bind('<<ComboboxSelected>>',show)
    if 'Patch keyboard' in buffer['values']:
        buffer.set('Patch keyboard')
    change_buffer()
    def data_set():
        address,field = current()
        return packet(int(midi.device.get()),address,encode(field,entry.get()))
    def apply(p):
        a=number(p[6:10])
        memory.update((a+i,x) for i,x in enumerate(p[10:-2]))
    def receive(p):
        nonlocal pending
        if pending is None or p[2:3]!=bytes([int(midi.device.get())-1]):
            return
        for msg in split_dump(p):
            a = number(msg[6:10])
            if a<=pending[0] and a+len(msg)-12>=pending[0]+pending[1]:
                apply(msg)
                pending=None
                show()
                status.set('Received parameter from instrument.')
    midi.listen=receive
    def read():
        nonlocal pending
        if getattr(midi,'reading',False):
            raise ValueError('A buffer read is in progress')
        a,field=current()
        midi.connect(True)
        pending=(a,field[1],time.monotonic())
        token=pending
        midi.send(packet(int(midi.device.get()),a,digits(field[1],4),True))
        status.set('Waiting for the instrument…')
        def timeout():
            nonlocal pending
            if pending==token:
                pending=None
                status.set('Read timed out. Check both ports and the instrument device ID.')
        midi.root.after(3000,timeout)
    def send():
        p=data_set()
        midi.send(p)
        apply(p)
        status.set('Sent parameter.')
    def load():
        path=filedialog.askopenfilename(filetypes=[('SysEx','*.syx')])
        if path:
            messages=split_dump(Path(path).read_bytes())
            for p in messages:
                apply(p)
            show()
            status.set(f'Loaded {len(messages)} messages into the offline editor.')
    def sections():
        return [v for k,v in groups.items() if k.startswith(buffer.get()+'/')]
    def read_buffer():
        blocks=sections()
        def complete(data):
            for (address,_,_),raw in zip(blocks,data):
                memory.update((address+i,x) for i,x in enumerate(raw))
            show()
        midi.read_blocks(blocks,complete)
    def stage():
        apply(data_set())
        status.set('Stored edit in the offline dump.')
    def export_dump():
        if not memory:
            raise ValueError('Open a dump, read a buffer or store an edit first.')
        save_as(b''.join(memory_packets(memory,int(midi.device.get()))),'.syx')
    actions=row(parent)
    button(actions,'Read',read)
    button(actions,'Send',send)
    button(actions,'Open dump…',load)
    button(actions,'Save parameter…',lambda:save_as(data_set(),'.syx'))
    actions=row(parent)
    button(actions,'Read entire buffer',read_buffer)
    button(actions,'Store offline edit',stage)
    button(actions,'Save edited dump…',export_dump)

def librarian(parent,midi,model,status,document=None,document_path=None,clipboard=None,selected=None):
    from native_layout import dialog,menus,open_manual,toolbar_button
    root=parent.winfo_toplevel()
    main_window=document is None
    clipboard={} if clipboard is None else clipboard
    root.title('Fantom-X Librarian — Main' if main_window else (Path(document_path).name if document_path else 'Untitled'))
    pane=ttk.Frame(parent)
    pane.pack(fill='both',expand=True)
    dumps=tk.Toplevel(root)
    dumps.title('SysEx and MIDI files')
    dumps.withdraw()
    dumps.protocol('WM_DELETE_WINDOW',dumps.withdraw)
    bank=document if document is not None else initial_bank()
    if not main_window and not document_path:
        clipboard['untitled_count']=clipboard.get('untitled_count',0)+1
    title='Main' if main_window else Path(document_path).name if document_path else f"Untitled{clipboard['untitled_count']}"
    saved_rows=[section.copy() for section in bank.rows]
    def update_title():
        changed=not main_window and bank.rows!=saved_rows
        root.title(f"Fantom-X Librarian - [{title}{' *' if changed else ''}]")
    history=[]
    def checkpoint():
        history.append([records.copy() for records in bank.rows])
        if len(history)>24:history.pop(0)
    def undo():
        if history:
            bank.rows=history.pop()
            display()
    fxl_type=('Fantom-X library',('*.fxl','*.FXL'))
    svd_type=('Fantom-X user bank',('*.svd','*.SVD'))
    def save_library(choose=False,svd=False,force_fxl=False):
        nonlocal document_path,title,saved_rows
        path=document_path
        if choose or not path:
            prefer_svd=not force_fxl and (svd or bool(path and Path(path).suffix.lower()=='.svd'))
            ext='.svd' if prefer_svd else '.fxl'
            path=filedialog.asksaveasfilename(parent=root,defaultextension=ext,
                initialfile=(Path(path).stem if path else ('FANS' if prefer_svd else title))+ext,
                filetypes=[svd_type,fxl_type] if prefer_svd else [fxl_type,svd_type])
        if not path:return False
        path=Path(path)
        if path.suffix.lower()=='.svd':
            count=len(bank.rows[0])
            if not count or count%fans.COUNT:
                raise ValueError('SVD requires complete banks of 256 patches. Use Replace in an existing SVD, or save as FXL.')
            first=0
            if count>fans.COUNT:
                from tkinter import simpledialog
                groups=count//fans.COUNT
                group=simpledialog.askinteger('Export one SVD bank',
                    f'Choose a bank from 1 to {groups}. Each bank contains 256 consecutive patches in slot order.\n'
                    'Bank 1 starts at 1, bank 2 at 257, and so on.',
                    initialvalue=1,minvalue=1,maxvalue=groups,parent=root)
                if group is None:return False
                first=(group-1)*fans.COUNT
            subset=Bank()
            subset.rows[0]=bank.rows[0][first:first+fans.COUNT]
            template=bank.svd_template
            if template is None:
                source=filedialog.askopenfilename(parent=root,title='Choose an existing SVD to preserve its other banks',filetypes=[svd_type])
                if not source:return False
                template=Path(source).read_bytes()
            if path.exists() and path.read_bytes()!=template:
                raise ValueError('This SVD differs from the template. Choose a new filename to protect its other banks.')
            payload=fans.dump(subset,template)
            # SVD cannot store FXL memos or edits in the other document modes.
            export_only=count!=fans.COUNT or any(bank.rows[1:]) or any(any(memo_fields(row,0)[1]) for row in subset.rows[0])
            if export_only and not messagebox.askokcancel('Export patches',
                    f'Export patches {first+1}–{first+fans.COUNT} only? Other banks come from the SVD template. Save as FXL to keep the full library and memos.',parent=root):
                return False
            save_bytes(path,payload)
            status.set(f'Saved patches {first+1}–{first+fans.COUNT} to {path.name}. Other SVD banks preserved.')
            if export_only:
                if document_path and Path(document_path)==path:bank.svd_template=payload
                return False
            bank.svd_template=payload
        elif path.suffix.lower()=='.fxl':
            save_bytes(path,bank.dump())
            status.set(f'Saved {path.name}')
        else:raise ValueError('Use .fxl or .svd for the filename.')
        document_path=path
        if not main_window:
            title=path.name
            saved_rows=[section.copy() for section in bank.rows]
            update_title()
        return True
    def confirm_close():
        if not main_window and bank.rows!=saved_rows:
            answer=messagebox.askyesnocancel('Fantom-X Librarian',f'Save changes to {title}?',parent=root)
            if answer is None:return False
            if answer:
                needs_fxl=bank.svd_template is not None and (len(bank.rows[0])!=fans.COUNT or
                    any(bank.rows[1:]) or any(any(memo_fields(row,0)[1]) for row in bank.rows[0]))
                if not save_library(choose=needs_fxl,force_fxl=needs_fxl):return False
        return True
    documents=clipboard.setdefault('documents',{})
    if not main_window:documents[root]=confirm_close
    def close_document():
        if confirm_close():
            midi.stop_preview(owner=root)
            documents.pop(root,None)
            root.destroy()
    def exit_librarian():
        if getattr(midi,"writing",False):
            return
        if all(check() for check in list(documents.values())):
            midi.stop_preview()
            midi.root.destroy()
    if main_window and root.tk.call('tk','windowingsystem')=='aqua':
        root.createcommand('tk::mac::Quit',exit_librarian)
    root.protocol('WM_DELETE_WINDOW',exit_librarian if main_window else close_document)
    def initialize_selection():
        slots=box.curselection()
        if slots:
            checkpoint()
            for slot in slots:rows()[slot]=templates.rows[bank_index()][0]
            display()
    mode_labels=('Performance','Patch','Rhythm Set','Chord','Arpeggio','Rhythm Group','Rhythm Pattern')
    bank_indices=(1,0,2,5,3,6,4)
    kind=ttk.Combobox(pane,values=mode_labels,state='readonly')
    def bank_index():
        return bank_indices[kind.current()]
    def select_bank(index):
        kind.current(bank_indices.index(index))
    select_bank(0)
    class Grid(ttk.Treeview):
        # Item IDs are one-based instrument numbers, independent of display order.
        def curselection(self):
            return [int(item)-1 for item in self.selection()]

        def selection_set(self,i):
            number=len(rows()) if i=='end' else i+1
            if self.exists(str(number)):
                super().selection_set(str(number))

    headings={'number':'Number','name':'Name','category':'Category'}
    headings.update({f'memo{i}':f'Memo{i}' for i in range(1,5)})
    box=Grid(pane,columns=tuple(headings),show='headings',selectmode='extended')
    from tkinter import font
    heading_font=font.nametofont('TkHeadingFont',root=root)
    name_width=max(heading_font.measure(mode+' Name ▼') for mode in mode_labels)+20
    box.column('name',width=max(100,name_width),minwidth=50,stretch=False)
    def rows():
        return bank.rows[bank_index()]
    sort_orders={}
    def sort_grid(column=None):
        index=bank_index()
        current,descending=sort_orders.get(index,('number',False))
        if column is not None:
            descending=not descending if column==current else False
            current=column
            sort_orders[index]=(current,descending)
        arrow=' ▼' if descending else ' ▲'
        headings['name']=kind.get()+' Name'
        for key,label in headings.items():
            box.heading(key,text=label+(arrow if key==current else ''))
        numbers=list(range(1,len(rows())+1))
        if current!='number':
            numbers.sort(key=lambda n:box.set(str(n),current).casefold(),reverse=descending)
        elif descending:
            numbers.reverse()
        box.set_children('',*map(str,numbers))
        if column is not None:
            box.yview_moveto(0)
            preview.after_idle(paint_preview)

    for key,label in headings.items():
        box.heading(key,command=lambda column=key:sort_grid(column))
        if key!='name':
            width=heading_font.measure(label+' ▼')+20
            box.column(key,width=max(width,86 if key=='number' else 50),minwidth=30,stretch=False)

    def row_values(i,record):
        category=''
        if bank_index()==0:
            common=record_blocks(record,1)[0]
            offset=model['blocks']['PatchCommon'].get('patchCategory',[None])[0]
            if offset is not None and offset<len(common):
                category=categories[common[offset]].strip().split(' ')[0] if common[offset]<len(categories) else ''
        try:
            memos=[m.decode('cp1252','replace') for m in memo_fields(record,bank_index())[1]]
        except ValueError:
            memos=['']*4
        return (i,sound_name(record,bank_index()),category,*memos)

    def display(event=None):
        update_title()
        box.delete(*box.get_children())
        selection_changed()
        for i,record in enumerate(rows(),1):
            box.insert('', 'end',iid=str(i),values=row_values(i,record))
        sort_grid()
        preview.after_idle(paint_preview)
    def edit_cell(event):
        item=box.identify_row(event.y)
        column=box.identify_column(event.x)
        if item and column in ('#1','#2','#3') and bank_index() in PREVIEW_KINDS:
            box.selection_set(int(item)-1)
            audition(True)
            return
        if not item or column not in ('#4','#5','#6','#7'):return
        row=int(item)-1
        index=int(column[1:])-4
        _,memos,_=memo_fields(rows()[row],bank_index())
        from tkinter import simpledialog
        value=simpledialog.askstring(f'Memo{index+1}',sound_name(rows()[row],bank_index()),
                                     initialvalue=memos[index].decode('cp1252','replace'),parent=root)
        if value is not None:
            updated=edit_memo(rows()[row],bank_index(),index,value)
            checkpoint()
            rows()[row]=updated
            memo_column=f'memo{index+1}'
            box.set(item,memo_column,value)
            if sort_orders.get(bank_index(),('number',False))[0]==memo_column:
                sort_grid()
                box.see(item)
                preview.after_idle(paint_preview)
            update_title()
    box.bind('<Double-1>',edit_cell)
    categories=json.loads((ROOT/'categories.json').read_text())
    if not main_window:
        select_bank(selected if selected is not None else next((i for i,r in enumerate(bank.rows) if r),0))
    def change_mode(event):
        midi.stop_preview(owner=root)
        display()
    kind.bind('<<ComboboxSelected>>',change_mode)
    def child_document(data,path=None,selected=None):
        child=tk.Toplevel(midi.root)
        child.geometry(root.geometry().split('+')[0])
        frame=ttk.Frame(child);frame.pack(fill='both',expand=True)
        librarian(frame,midi,model,status,data,path,clipboard,selected)
    def open_bank(merge=False):
        nonlocal bank
        path=filedialog.askopenfilename(parent=root,filetypes=[('Fantom-X libraries',fxl_type[1]+svd_type[1]),fxl_type,svd_type])
        if path:
            data=Path(path).read_bytes()
            other=fans.load(data) if data[2:6]==b'SVD1' else Bank.load(data)
            if merge and main_window:
                raise ValueError('Merge into a library document. The Main window has fixed user slots.')
            if merge:
                checkpoint()
                for dst,src in zip(bank.rows,other.rows):
                    dst.extend(src)
            else:
                child_document(other,path)
                return
            select_bank(next((i for i,section in enumerate(bank.rows) if section),0))
            display()
            status.set(f'Loaded {Path(path).name}')
    def edit(action):
        if not box.curselection():
            return
        i=box.curselection()[0]
        records=rows()
        if main_window and action in ('Remove','Duplicate'):return
        checkpoint()
        if action=='Duplicate':
            records.insert(i,records[i])
        elif action=='Remove':
            for slot in reversed(sorted(box.curselection())):records.pop(slot)
        else:
            j=i+(-1 if action=='Up' else 1)
            if not 0<=j<len(records):
                return
            records[i],records[j]=records[j],records[i]
            i=j
        display()
        if records:
            box.selection_set(min(i,len(records)-1))
    def sections():
        index=bank_index()
        return temporary_sections(index,model,templates.rows[index][0])
    def hardware_indices(index):
        return transfer_indices(index, midi.instrument.get()=='Fantom-XR')
    def record_packets(hardware=False):
        if not box.curselection():
            raise ValueError('Select a library record first.')
        indices = hardware_indices(bank_index()) if hardware else None
        return list(record_messages(rows()[box.curselection()[0]],sections(),int(midi.device.get()),indices))
    def export_record():
        save_as(b''.join(record_packets()),'.syx')
    def read_sound():
        dest=bank_index()
        destination_slot=next(iter(box.curselection()),0)
        indices = hardware_indices(dest)
        plan = sections()
        def complete(blocks):
            original = bank.rows[dest][destination_slot] if main_window else templates.rows[dest][0]
            record = received_record(dest,indices,blocks,original)
            checkpoint()
            if main_window:
                bank.rows[dest][destination_slot]=record
            else:bank.rows[dest].append(record)
            select_bank(dest)
            display()
            box.selection_set(destination_slot if main_window else 'end')
        midi.read_blocks([plan[i] for i in indices],complete,root,'Reading current edit buffer')
    def stop_preview():
        midi.stop_preview(manual=True)
    def audition(play=False):
        midi.audition(root,record_packets(hardware=True),play,bank_index())
    templates=initial_bank()
    def transfer(write,all_slots):
        index=bank_index()
        slots=list(range(len(rows()))) if all_slots else box.curselection()
        if not slots:return
        if getattr(midi,'reading',False) or getattr(midi,'writing',False):
            raise ValueError('A transfer is already in progress')
        scope = 'all' if all_slots else 'selected'
        description = f'{kind.get()} · {scope} ({len(slots)})'
        indices = hardware_indices(index)
        plans=[user_sections(index,slot,model,templates.rows[index][0]) for slot in slots]
        if write:
            device=int(midi.device.get())
            batches = [list(record_messages(bank.rows[index][slot],plan,device,indices))
                       for slot,plan in zip(slots,plans)]
            if not messagebox.askokcancel('Write user memory',
                    f'Overwrite {len(slots)} {kind.get()} slot(s) in the connected Fantom-X user bank?',parent=root):
                return
            labels = [f'#{slot+1} {sound_name(bank.rows[index][slot],index) or "(unnamed)"}'
                      for slot in slots]
            checks = []
            for slot,plan in zip(slots,plans):
                blocks = record_blocks(bank.rows[index][slot],len(plan))
                checks.append([(plan[i][0],blocks[i]) for i in indices])
            midi.write_slots(root,f'Writing {description}',batches,labels,checks)
        else:
            position = 0
            completed = 0
            def receive_block(blocks):
                nonlocal position,completed
                end = position + len(indices)
                if len(blocks) < end:
                    return None
                slot = slots[completed]
                old = bank.rows[index][slot]
                record = received_record(index,indices,blocks[position:end],old)
                if completed == 0:
                    checkpoint()
                bank.rows[index][slot] = record
                completed += 1
                position = end
                if bank_index() == index:
                    box.item(str(slot+1),values=row_values(slot+1,record))
                    if sort_orders.get(index,('number',False))[0] in ('name','category'):
                        sort_grid()
                        preview.after_idle(paint_preview)
                return f'Read {completed}/{len(slots)} · #{slot+1} {sound_name(record,index)}'
            midi.read_blocks([plan[i] for plan in plans for i in indices],None,
                             root,f'Reading {description}',on_block=receive_block)
    read_all=lambda:transfer(False,True)
    write_all=lambda:transfer(True,True)
    read_selected=lambda:transfer(False,False)
    write_selected=lambda:transfer(True,False)
    selected_read=ttk.Button(pane,text='Selected',command=read_selected,state='disabled')
    selected_write=ttk.Button(pane,text='Selected',command=write_selected,state='disabled')
    selection_count=tk.StringVar(master=parent)
    def selection_changed(event=None):
        count=len(box.selection())
        selection_count.set(f'{count:,} selected')
        state=['!disabled'] if count else ['disabled']
        selected_read.state(state)
        selected_write.state(state)
    box.bind('<<TreeviewSelect>>',selection_changed)
    preview_title=ttk.Label(pane,text='Preview')
    preview_labels=ttk.Label(pane,text='Stop/Start')
    dialog(pane,4111 if main_window else 4136,{4283:preview_title,4284:preview_labels,4265:kind,4130:box,4267:ttk.Button(pane,text='All',command=read_all),4268:selected_read,
         4269:ttk.Button(pane,text='All',command=write_all),4270:selected_write})
    box.place(x=80,y=90,relwidth=1,width=-90,relheight=1,height=-100)
    preview=tk.Canvas(pane,width=70,highlightthickness=0)
    preview.place(x=5,y=112,width=72,relheight=1,height=-138)
    def paint_preview(*args):
        preview.delete('all')
        supported=bank_index() in PREVIEW_KINDS
        preview_title.configure(text='Preview' if supported else '')
        preview_labels.configure(text='Stop/Start' if supported else '')
        if not supported:
            return
        y=0
        while y<box.winfo_height():
            item=box.identify_row(y)
            bounds=box.bbox(item) if item else ()
            if not bounds:
                y+=1
                continue
            _,top,_,height=bounds
            y=max(y+1,top+height)
            top-=22
            for left in (4,38):
                tag=f'{left}-{item}'
                face='#862936' if left==4 else '#126345'
                preview.create_rectangle(left,top+1,left+28,top+height-1,outline=face,fill=face,tags=tag)
                cx,cy=left+14,top+height/2
                radius=min(5,max(2,(height-4)//2))
                if left==4:
                    preview.create_rectangle(cx-radius,cy-radius,cx+radius,cy+radius,
                                             outline='',fill='white',tags=tag)
                else:
                    preview.create_polygon(cx-radius,cy-radius,cx+radius+1,cy,cx-radius,cy+radius,
                                           outline='',fill='white',tags=tag)
                def clicked(event,item=item,left=left):
                    if left==4:stop_preview()
                    else:
                        box.selection_set(int(item)-1)
                        audition(True)
                preview.tag_bind(tag,'<Button-1>',clicked)
    scroll=ttk.Scrollbar(pane,orient='vertical',command=box.yview)
    scroll.place(relx=1,x=-18,y=90,width=16,relheight=1,height=-100)
    def scrolled(first,last):
        scroll.set(first,last)
        preview.after_idle(paint_preview)
    box.configure(yscrollcommand=scrolled)
    horizontal=ttk.Scrollbar(pane,orient='horizontal',command=box.xview)
    horizontal.place(x=80,rely=1,y=-23,relwidth=1,width=-100,height=16)
    box.configure(xscrollcommand=horizontal.set)
    box.place_configure(width=-100,height=-115)
    scroll.place_configure(height=-115)
    box.bind('<Configure>',lambda event:preview.after_idle(paint_preview))
    display()
    def duplicate_library():
        copy=Bank.load(bank.dump())
        copy.svd_template=bank.svd_template
        child_document(copy,selected=bank_index())
    def fresh():
        child_document(Bank())
    def select_all(event=None):
        box.focus_set()
        ttk.Treeview.selection_set(box,box.get_children())
        return 'break'
    shortcut='<Command-a>' if root.tk.call('tk','windowingsystem')=='aqua' else '<Control-a>'
    box.bind(shortcut,select_all)
    root.bind(shortcut,select_all)
    def copy_rows():
        selected=box.curselection()
        if selected:
            clipboard.update(kind=bank_index(),records=[rows()[i] for i in selected])
            status.set(f'Copied {len(selected)} rows.')
    def paste_rows(replace):
        copied=clipboard.get('records',[])
        if not copied or clipboard.get('kind')!=bank_index():
            messagebox.showinfo('Paste rows','Copy rows from the same mode first.',parent=root)
            return
        selection=box.curselection()
        target=rows()
        capacity=len(target)
        if main_window and not selection:
            messagebox.showinfo('Paste rows','Select the first destination slot in Main.',parent=root)
            return
        i=selection[0] if selection else capacity
        end=i+len(copied)
        if main_window and end>capacity:
            messagebox.showinfo('Rows do not fit',
                f'Copied {len(copied)} rows. Only {capacity-i} fit from slot {i+1} '
                f'in this {capacity}-slot bank. Copy fewer rows or insert into a library window.',parent=root)
            return
        checkpoint()
        target[i:end if replace else i]=copied
        if main_window:
            del target[capacity:]
        display()
        ttk.Treeview.selection_set(box,[str(n+1) for n in range(i,end)])
        box.see(str(i+1))
        status.set(f'Pasted {len(copied)} rows starting at {i+1}.' +
                   (' Main has changed locally. No MIDI sent.' if main_window else ''))
    def export_bank_smf(all_rows):
        from protocol import export_smf
        index=bank_index()
        slots=range(len(rows())) if all_rows else box.curselection()
        if not slots:return
        messages=[]
        for slot in slots:
            plan=user_sections(index,slot,model,templates.rows[index][0])
            messages.extend(record_messages(rows()[slot],plan,int(midi.device.get())))
        save_as(export_smf(messages),'.mid')
    def import_bank_smf():
        from protocol import import_smf
        path=filedialog.askopenfilename(parent=root,filetypes=[('Standard MIDI file','*.mid *.midi')])
        if path:
            count=import_user_messages(import_smf(path),bank,model,templates)
            display()
            status.set(f'Imported {count} user slots.')
    midi_commands={'Import SMF...':import_bank_smf,'Read All Data':read_all,'Read Selected Data':read_selected,'Write All Data':write_all,
                   'Write Selected Data':write_selected} if main_window else {}
    status_bar=ttk.Frame(parent)
    ttk.Label(status_bar,textvariable=selection_count,anchor='e').pack(side='right',padx=8)
    ttk.Label(status_bar,textvariable=status,anchor='w').pack(side='left',fill='x',expand=True)
    status_bar.pack(side='bottom',fill='x',before=pane)
    def toggle_toolbar():
        if toolbar.winfo_manager():toolbar.pack_forget()
        else:toolbar.pack(side='top',fill='x',before=pane)
    def toggle_status():
        if status_bar.winfo_manager():status_bar.pack_forget()
        else:status_bar.pack(side='bottom',fill='x',before=pane)
    bar=menus(root,'Fantom-XLibrarian4097',{**midi_commands,'Tool Bar':toggle_toolbar,'Status Bar':toggle_status,'All Data...':lambda:export_bank_smf(True),'Selected Data...':lambda:export_bank_smf(False),'New':fresh,'Open...':open_bank,'Copy':copy_rows,'Insert':lambda:paste_rows(False),'Replace':lambda:paste_rows(True),'Duplicate':duplicate_library,
        **({'Delete':lambda:edit('Remove'),'Cut':lambda:cut(),'Close':close_document} if not main_window else {}),
        'Undo':undo,'Initialize':initialize_selection,'Select All':select_all,
        'Save':save_library,'Save As...':lambda:save_library(True),'Exit':exit_librarian,
        'Set Up MIDI Devices...':midi.show_devices})
    toolbar=ttk.Frame(parent)
    toolbar.pack(side='top',fill='x',before=pane)
    toolbar.images=[]
    def cut():
        checkpoint()
        copy_rows()
        for i in sorted(box.curselection(),reverse=True):rows().pop(i)
        display()
    actions_by_index=[fresh,open_bank,save_library,
                      undo,None if main_window else cut,copy_rows,lambda:paste_rows(False),
                      lambda:paste_rows(True),None if main_window else lambda:edit('Remove'),lambda:open_manual(root,'Librarian')]
    for index,action in enumerate(actions_by_index):
        toolbar_button(toolbar,index,action,7 if index in (3,9) else 0)
    extras=tk.Menu(bar,tearoff=False)
    bar.add_cascade(label='Library tools',menu=extras)
    for label,cmd in [('Read current edit buffer',read_sound),('Load selected into edit buffer',audition),('Merge…',lambda:open_bank(True)),('Save patches as SVD…',lambda:save_library(True,True)),('Export selected SysEx…',export_record),('Move up',lambda:edit('Up')),
                     ('Move down',lambda:edit('Down')),('SysEx and MIDI files…',dumps.deiconify)]:
        extras.add_command(label=label,command=cmd)
    items=[]
    listing=tk.Listbox(dumps,height=8,exportselection=False)
    listing.pack(fill='both',expand=True)
    def add(label,packets):
        items.append(packets)
        listing.insert('end',f'{label} ({len(packets)} messages)')
    def load():
        for path in filedialog.askopenfilenames(filetypes=[('SysEx or MIDI','*.syx *.mid *.midi')]):
            p=Path(path)
            if p.suffix.lower()=='.syx':
                data=p.read_bytes()
            else:
                data=b''.join(bytes(m.bytes()) for m in mido.merge_tracks(mido.MidiFile(p).tracks) if m.type=='sysex')
            add(p.name,split_dump(data))
    def send():
        if not listing.curselection():
            return
        messages=items[listing.curselection()[0]]
        if not messagebox.askokcancel('Send SysEx',f'Send {len(messages)} messages to their stored device IDs and addresses?'):
            return
        output=midi.connect()
        for p in messages:
            output.send(mido.Message.from_bytes(p))
            time.sleep(max(0.02,len(p)/3125))
        status.set(f'Sent {len(messages)} messages.')
    capturing=None
    def capture():
        nonlocal capturing
        if getattr(midi,'reading',False):
            raise ValueError('A bank read is in progress')
        if capturing is None:
            midi.connect(True)
            capturing=[]
            status.set('Receiving. Click Finish capture when the dump is complete.')
            capture_btn.configure(text='Finish capture')
        else:
            if capturing:
                add('MIDI capture',capturing)
            status.set(f'Captured {len(capturing)} messages.')
            capturing=None
            capture_btn.configure(text='Receive dump')
    def listen(p):
        if capturing is not None:
            capturing.extend(split_dump(p))
            status.set(f'Received {len(capturing)} messages.')
    if main_window:midi.listen=listen
    actions=row(dumps)
    button(actions,'Add files…',load)
    button(actions,'Send selected',send)
    button(actions,'Save combined…',lambda:save_as(b''.join(p for group in items for p in group),'.syx') if items else None)
    capture_btn=ttk.Button(actions,text='Receive dump',command=capture)
    capture_btn.pack(side='left')

def main(mode):
    root=tk.Tk()
    root.title('Fantom-X '+mode)
    root.geometry('760x600')
    root.report_callback_exception=lambda kind,error,tb:messagebox.showerror(mode,str(error))
    body=ttk.Frame(root,padding=0 if mode=='Librarian' else 16)
    body.pack(fill='both',expand=True)
    import sys
    suffix='-mac.png' if sys.platform=='darwin' else '.png'
    icon=tk.PhotoImage(file=ROOT/'icons'/('Fantom-X '+mode+suffix))
    root.iconphoto(True,icon)
    status=tk.StringVar(value='Ready')
    if mode!='Librarian':ttk.Label(body,textvariable=status,wraplength=700).pack(side='bottom',anchor='w',pady=5)
    if mode=='Librarian':
        setup=tk.Toplevel(root);setup.title('Set Up MIDI Devices');setup.withdraw()
        setup.protocol('WM_DELETE_WINDOW',setup.withdraw)
    else:
        setup=body
    ports=ttk.LabelFrame(setup,text='MIDI connection',padding=6)
    ports.pack(side='bottom',fill='x')
    midi=Midi(root,ports,status,librarian_mode=mode=='Librarian')
    with gzip.open(ROOT/'model.json.gz','rt') as f:
        model=json.load(f)
    (editor if mode=='Editor' else librarian)(body,midi,model,status)
    midi.poll()
    root.mainloop()
