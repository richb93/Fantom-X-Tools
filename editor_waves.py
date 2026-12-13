"""Wave controls shared by Patch WG, Rhythm WMT and both main panels."""
from functools import lru_cache
import tkinter as tk
from tkinter import simpledialog

GROUP='fantomXWaveGroupSelect'
INDEX='fantomXWaveIndexSelect'
GROUPS={(0,1):'INT A',(0,2):'INT B',**{(1,i):f'SRX-{i:02}' for i in range(1,13)},
        (2,1):'SAMPLE USER',(2,2):'SAMPLE CARD',(3,1):'MULTISAMPLE USER',(3,2):'MULTISAMPLE CARD'}

@lru_cache(maxsize=24)
def names(layout,group):
    family,bank=group
    key={(0,1):'internalWaveNameTableA',(0,2):'internalWaveNameTableB'}.get(group)
    if family==1:key=f'srx{bank:02}WaveNameTable'
    raw=layout.maps['stringTable'].get(key,{}).get('table','')
    return tuple(s.strip() for s in raw.rstrip().rstrip(',').split(',')) if raw else ()

def group_of(layout,c):
    return tuple(layout.value(c[k]) for k in ('waveGroupTypeValueRef','waveGroupIDValueRef'))

def caption(layout,c):
    group=group_of(layout,c)
    if c['type']==GROUP:
        return GROUPS.get(group,f'Group {group[0]} / {group[1]}')
    value=layout.value(c['valueRef'])
    if not value:return 'OFF'
    table=names(layout,group)
    return f'{value:04}  '+(table[value-1] if 1<=value<=len(table) else '')

def pair(editor,c):
    layout=editor.layout
    other=layout.value(c['complementValueRef'])
    value=other-int(c['complementDirection'])
    table=names(layout,group_of(layout,c))
    if not other or not 1<=value<=(len(table) or 16384):
        editor.status.set('Choose a neighbouring wave on the other channel first.')
        return
    editor.set_parameter(c['valueRef'],value)

def popup(editor,c,position):
    layout=editor.layout
    group=group_of(layout,c)
    previous=getattr(editor,'wave_popup',None)
    if previous is not None:previous.destroy()
    menu=editor.wave_popup=tk.Menu(editor.root,tearoff=False)
    if c['type']==GROUP:
        def select(code):
            if code==group:return
            editor.set_group(c,code)
        for code,label in GROUPS.items():
            if code in ((1,1),(2,1),(3,1)):menu.add_separator()
            menu.add_command(label=label+('  ✓' if group==code else ''),command=lambda code=code:select(code))
    else:
        table=names(layout,group)
        current=layout.value(c['valueRef'])
        def select(value):editor.set_parameter(c['valueRef'],value)
        def numeric():
            value=simpledialog.askinteger('Wave number','Wave number (0 = OFF)',parent=editor.root,
                                           initialvalue=current,minvalue=0,maxvalue=len(table) or 16384)
            if value is not None:select(value)
        menu.add_command(label='OFF'+('  ✓' if not current else ''),command=lambda:select(0))
        menu.add_command(label='Enter wave number…',command=numeric)
        def populate(leaf,start):
            if leaf.index('end') is not None:return
            for i in range(start,min(start+32,len(table))):
                label=f'{i+1:04}  {table[i]}'+('  ✓' if current==i+1 else '')
                leaf.add_command(label=label,command=lambda value=i+1:select(value))
        for start in range(0,len(table),32):
            leaf=tk.Menu(menu,tearoff=False)
            leaf.configure(postcommand=lambda m=leaf,s=start:populate(m,s))
            end=min(start+32,len(table))
            menu.add_cascade(label=f'{start+1:04}–{end:04}'+('  ✓' if start<current<=end else ''),menu=leaf)
    try:menu.tk_popup(*position)
    finally:menu.grab_release()
