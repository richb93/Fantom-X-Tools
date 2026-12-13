"""Collect application callbacks and run them on in-memory test doubles."""
import csv,json
from contextlib import ExitStack
from unittest.mock import Mock,patch
from pathlib import Path
from tempfile import TemporaryDirectory
import skin_editor as skin
from protocol import split_dump
from collections import Counter

def intended(section,label):
    if section=='Window':return 'Open or bring forward '+label
    if section=='File / Export SMF':return 'Export '+label.rstrip('.')+' as Standard MIDI File'
    if section=='Edit / Initialize':return 'Reset current '+label+' to initial values'
    if section=='Edit / Copy':return 'Copy '+label+' settings'
    if section=='Edit / Paste':return 'Apply copied settings to '+label
    return {'Open':'Load an Editor document','Save':'Save the Editor document',
            'Save As':'Save under a new filename','Help':'Open Editor manual',
            'X1':'Restore original panel size','X2':'Double panel size',
            'Synchronize':'Refresh instrument temporary settings and sound name lists after Librarian changes',
            'Read Sample Names':'Read sample and sample patch names from the instrument',
            'Copy MIDI Message to Clipboard':'Copy the displayed hexadecimal message',
            'Import SMF':'Load SysEx data from a Standard MIDI File',
            'Import Fantom-S Editor File':'Load a Fantom-S Editor document',
            'Exit':'Close Editor','Tool Bar':'Toggle toolbar','Status Bar':'Toggle status bar',
            'Set Up MIDI Devices':'Configure model, device ID and ports'}.get(label.rstrip('.'),label)

def run():
    with ExitStack() as stack:
        folder=Path(stack.enter_context(TemporaryDirectory()))
        def fake(name):
            return stack.enter_context(patch(name))
        for t in ('tk.Tk','tk.Toplevel','tk.Menu','tk.Canvas','tk.StringVar','ttk.Frame','ttk.Scrollbar','ttk.Label'):
            fake('skin_editor.'+t)
        stack.enter_context(patch('skin_editor.ImageTk.PhotoImage',lambda im:im))
        root=skin.tk.Tk.return_value
        root.winfo_screenwidth.return_value=1920
        root.winfo_screenheight.return_value=1080
        skin.tk.Toplevel.return_value.winfo_screenwidth.return_value=1920
        skin.tk.Toplevel.return_value.winfo_screenheight.return_value=1080
        midi=fake('studio.Midi').return_value
        midi.device.get.return_value='17'
        midi.read_settings.return_value={'model':'Fantom-X keyboard'}
        midi.reading=midi.writing=False
        fake('tkinter.messagebox.askokcancel').return_value=False
        fake('skin_editor.filedialog.askopenfilenames').return_value=()
        midi.dest.get.return_value='out'
        fake('native_layout.open_manual')
        fake('native_layout.show_about')
        fake('studio.main')
        fake('skin_editor.filedialog.askopenfilename').return_value=''
        fake('skin_editor.filedialog.asksaveasfilename').return_value=str(folder/'test.fax')
        save=fake('studio.save_as')
        menus=fake('native_layout.menus')
        toolbar=fake('native_layout.toolbar_button')
        skin.main()
        commands=menus.call_args.args[2]
        editor=commands['Copy MIDI Message to Clipboard'].__self__
        editor.change_mode(1)
        message=midi.send.call_args.args[0].hex(' ').upper()
        assert message=='F0 41 10 00 6B 12 01 00 00 00 00 7F F7'
        assert editor.canvas.itemconfigure.call_args.kwargs['text']==message
        assert any(call.kwargs.get('tags')=='message' and call.kwargs['text']==message for call in editor.canvas.create_text.call_args_list)
        commands['Copy MIDI Message to Clipboard']()
        root.clipboard_append.assert_called_with(message)
        actions=[]
        for call in toolbar.call_args_list:
            _,index,fn,*_=call.args
            actions.append(('Toolbar',{1:'Open',2:'Save',9:'Help',10:'X1',11:'X2'}[index],fn))
        def walk(items,path=()):
            for label,children in items:
                if children:walk(children,path+(label,))
                elif label:actions.append((' / '.join(path),label,commands.get(path+(label,),commands.get(label))))
        walk(json.loads((skin.ROOT/'menus.json').read_text())['Fantom-XEditor3072'])
        for call in skin.tk.Menu.return_value.add_command.call_args_list:
            actions.append(('Samples' if 'WAV' in call.kwargs['label'] else 'Window',call.kwargs['label'],call.kwargs['command']))
        rows=[]
        for section,label,fn in actions:
            result='Callback ran'
            note=''
            try:
                if section=='Help':
                    result='Framework binding reviewed'
                    note='Native About dialog or bundled manual'
                elif not fn:result='Disabled'
                else:
                    if section=='Edit / Paste':commands['Edit','Copy',label]()
                    midi.send.reset_mock()
                    save.reset_mock()
                    fn()
                    if section=='Edit / Paste':
                        assert midi.send.called
                        for call in midi.send.call_args_list:split_dump(call.args[0])
                        result='Paste emitted valid SysEx'
                    elif section=='File / Export SMF':
                        assert save.call_args.args[0][:4]==b'MThd'
                        result='Generated MIDI file'
                    elif label.startswith(('Open','Import')):result='File chooser requested'
                    elif label.startswith('Save'):
                        assert (folder/'test.fax').is_file()
                        result='Test document saved'
                    elif label=='Read Sample Names':result='Current sample request only'
                    elif section=='Edit / Initialize' or label=='Synchronize':result='Confirmation cancelled'
                    elif section=='Window':result='Panel callback ran'
                    elif label.startswith('Copy MIDI'):result='Display and clipboard match'
            except Exception as error:result='Error';note=repr(error)
            rows.append([section,label,result,note,intended(section,label)])
        import editor_sounds as sounds
        with ExitStack() as ui:
            for item in ('Entry','Treeview','Button'):
                ui.enter_context(patch('editor_sounds.ttk.'+item))
            skin.tk.StringVar.return_value.get.return_value=''
            table=sounds.ttk.Treeview.return_value
            table.insert.side_effect=(str(i) for i in range(5000))
            table.selection.return_value=('0',)
            sounds.selector(editor,False,16,True)
            buttons={c.kwargs['text']:c.kwargs['command'] for c in sounds.ttk.Button.call_args_list}
            buttons['Read USER names']()
            assert len(midi.read_blocks.call_args.args[0])==288
            with patch.object(editor,'choose_sound') as selected:
                buttons['Select']()
                selected.assert_called_once()
                buttons['Cancel']()
                selected.assert_called_once()
            with patch('editor_waves.tk.Menu') as wave_menu,patch('editor_waves.simpledialog.askinteger',return_value=2):
                control=next(c for x,y,c in editor.layout.walk(editor.layout.windows[0]) if c['type']==skin.waves.INDEX)
                skin.waves.popup(editor,control,(0,0))
                wave_menu.return_value.add_command.call_args_list[1].kwargs['command']()
                assert editor.layout.value(control['valueRef'])==2
        rows.extend([
            ['MIDI setup','Refresh ports','Mock ports checked','test_editor_controls.py','Rescan MIDI ports without losing preferences'],
            ['MIDI setup','OK','Binding reviewed','Closes setup window','Dismiss setup after settings auto-save'],
            ['Sound menu','Read USER names','Mock read requested','Checks USER bank sizes','Retrieve names without writing any sound data'],
            ['Category selector','Select','Mock selection checked','','Load chosen sound into the active part'],
            ['Category selector','Cancel','Callback ran','','Dismiss without selecting a sound'],
            ['Progress','Cancel','Binding reviewed','Read operation','Cancel pending read and restore previous MIDI listener'],
            ['Wave menu','Enter wave number','Numeric dialog simulated','','Select a wave by number or 0 for OFF']])
        print(len(rows),Counter(r[2] for r in rows))
        with (skin.ROOT.parent/'Editor-Commands.csv').open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.writer(f)
            writer.writerow(['Location','Command','Offline result','Notes','Intended function'])
            writer.writerows(rows)
        assert not any(row[2]=='Error' for row in rows)
if __name__=='__main__':run()
