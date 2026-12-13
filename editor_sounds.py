"""Sound lists from Roland's XR catalogue plus live USER bank names."""
import csv,json
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from functools import lru_cache
from librarian_midi import BANKS
from fxl import SLOT_COUNTS

ROOT=Path(__file__).resolve().parent
MSB=(87,85,86)
TYPES=('Patch','Performance','Rhythm')

@lru_cache
def presets():
    result=[]
    for line in (ROOT/'skin'/'PresetNameXR2.txt').read_text('ascii').splitlines()[2:]:
        if not line.strip():continue
        family,raw=line.split(None,1)
        name,msb,lsb,program,*cat=next(csv.reader([raw],escapechar=chr(92)))
        kind=TYPES.index(family)
        code=(int(msb),int(lsb),int(program))
        result.append((kind,code,name.strip(),int(cat[0]) if cat else 0))
    return result

def user_codes(kinds):
    for k in kinds:
        for n in range(SLOT_COUNTS[k]):
            yield k,(MSB[k],n//128,n%128),BANKS[k][0]+BANKS[k][1]*n

def read_user_names(editor,kinds,parent,callback):
    targets=list(user_codes(kinds))
    def done(blocks):
        for (k,code,_),data in zip(targets,blocks,strict=True):
            editor.owner.user_names[code]=(data[:12].decode('ascii','replace').strip(' \0'),
                                           data[12] if k==0 else 0)
        callback()
    editor.midi.read_blocks([(a,None,13 if k==0 else 12) for k,_,a in targets],
                            done,parent,'Reading USER names')

def sound_menu(editor,performance,part,position):
    kinds=(1,) if performance else (0,2)
    current=editor.sound_code(part)
    old=getattr(editor,'sound_popup',None)
    if old is not None:old.destroy()
    menu=editor.sound_popup=tk.Menu(editor.root,tearoff=False)
    rows=[(k,code,*editor.owner.user_names.get(code,('',0))) for k,code,_ in user_codes(kinds)]
    rows.extend(row for row in presets() if row[0] in kinds)
    banks={}
    for row in rows:
        k,(_,lsb,program),name,cat=row
        bank='USER' if lsb<64 else 'PR-'+chr(65+lsb-64)
        banks.setdefault((k,bank),[]).append(row)

    def populate(sub,entries):
        if sub.index('end') is not None:return
        for row in entries:
            k,code,name,_=row
            _,lsb,program=code
            num=program+1+(128*lsb if lsb<64 else 0)
            label=f'{num:03}  {name or "USER"}'
            if code==current:label+='  ✓'
            sub.add_command(label=label,command=lambda r=row:editor.choose_sound(part,*r))

    for kind in kinds:
        if kind==2:menu.add_separator()
        for (k,bank),entries in banks.items():
            if k!=kind:continue
            label=('Rhythm Set ' if k==2 else '')+bank
            sub=tk.Menu(menu,tearoff=False)
            menu.add_cascade(label=label,menu=sub)
            # Bound menu height on small displays and defer large lists until opened.
            if len(entries)<=32:
                populate(sub,entries)
            else:
                for start in range(0,len(entries),32):
                    group=entries[start:start+32]
                    leaf=tk.Menu(sub,tearoff=False)
                    leaf.configure(postcommand=lambda m=leaf,g=group:populate(m,g))
                    sub.add_cascade(label=f'{start+1:03}–{start+len(group):03}',menu=leaf)
    menu.add_separator()
    menu.add_command(label='Read USER names',state='normal' if editor.midi.source.get() and editor.midi.dest.get() else 'disabled',
                     command=lambda:read_user_names(editor,kinds,editor.root,
                         lambda:editor.status.set('USER names updated.')))
    try:menu.tk_popup(*position)
    finally:menu.grab_release()

def selector(editor,performance,part,category=False,position=None):
    if not category:
        return sound_menu(editor,performance,part,position or editor.root.winfo_pointerxy())
    kinds=(1,) if performance else (0,2)
    cache=editor.owner.user_names
    categories=[s.strip() for s in json.loads((ROOT/'categories.json').read_text())]
    dialog=tk.Toplevel(editor.root)
    dialog.title('Select Performance' if performance else 'Select Patch or Rhythm Set')
    dialog.transient(editor.root)
    panel=ttk.Frame(dialog,padding=10)
    panel.pack(fill='both',expand=True)
    query=tk.StringVar(master=dialog)
    ttk.Label(panel,text='Search by name, bank or number' if performance else 'Search by name, bank, number or category').pack(anchor='w')
    search=ttk.Entry(panel,textvariable=query)
    search.pack(fill='x',pady=(0,6))
    area=ttk.Frame(panel)
    area.pack(fill='both',expand=True)
    table=ttk.Treeview(area,columns=('bank','slot','sound','category'),show='headings',height=17,selectmode='browse')
    for key,text,width in zip(table['columns'],('Bank','No.','Name','Category'),(135,55,175,185)):
        table.heading(key,text=text)
        table.column(key,width=width,stretch=key=='sound')
    if performance:table.configure(displaycolumns=('bank','slot','sound'))
    scroll=ttk.Scrollbar(area,command=table.yview)
    scroll.pack(side='right',fill='y')
    table.configure(yscrollcommand=scroll.set)
    table.pack(fill='both',expand=True)
    footer=ttk.Frame(panel)
    footer.pack(fill='x',pady=(8,0))
    options={}
    def refresh(*_):
        table.delete(*table.get_children())
        options.clear()
        rows=[row for row in presets() if row[0] in kinds]
        for k,code,_ in user_codes(kinds):
            rows.append((k,code,*cache.get(code,('',0))))
        if category:rows.sort(key=lambda row:(row[3]==0,row[3],row[2]))
        for k,code,name,cat in rows:
            _,lsb,program=code
            bank='USER' if lsb<64 else 'PR-'+chr(65+lsb-64)
            num=program+1+(128*lsb if lsb<64 else 0)
            values=(TYPES[k]+' '+bank,f'{num:03}',name or '(read from device)',
                    categories[cat] if 0<cat<len(categories) else '')
            if query.get().casefold() not in ' '.join(values).casefold():continue
            iid=table.insert('','end',values=values)
            options[iid]=(k,code,name,cat)
        if options:
            current=editor.sound_code(part)
            iid=next((i for i,row in options.items() if row[1]==current),next(iter(options)))
            table.selection_set(iid)
            table.see(iid)
    def choose(event=None):
        if not table.selection():return
        if event and event.widget is table and event.keysym!='Return' and not table.identify_row(event.y):return
        row=options[table.selection()[0]]
        dialog.destroy()
        editor.choose_sound(part,*row)
    def read_names():
        def done():
            if dialog.winfo_exists():
                refresh()
                dialog.grab_set()
        read_user_names(editor,kinds,dialog,done)
    ttk.Button(footer,text='Read USER names',command=read_names,
               state='normal' if editor.midi.source.get() and editor.midi.dest.get() else 'disabled').pack(side='left')
    ttk.Button(footer,text='Select',command=choose).pack(side='right')
    ttk.Button(footer,text='Cancel',command=dialog.destroy).pack(side='right')
    table.bind('<Double-1>',choose)
    dialog.bind('<Return>',choose)
    dialog.bind('<Escape>',lambda e:dialog.destroy())
    query.trace_add('write',refresh)
    refresh()
    dialog.grab_set()
    search.focus_set()
