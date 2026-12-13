import json
import os
import subprocess
import sys
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox

ROOT=Path(__file__).resolve().parent

# FileVersion strings from the supplied Roland executables.
ORIGINAL_VERSIONS = {'Editor': '2.10', 'Librarian': '2.10', 'Sample Converter': '1.02'}

def toolbar_button(toolbar,index,action,gap,side='left'):
    style=ttk.Style(toolbar)
    style.layout('SquareToolbar.TButton',[('Toolbutton.focus',{'children':[('Toolbutton.label',{'sticky':'nswe'})]})])
    images=[tk.PhotoImage(master=toolbar,file=ROOT/'icons'/f'toolbar-{index}{suffix}.png')
            for suffix in ('','-disabled','-pressed','-active')]
    toolbar.images.extend(images)
    slot=ttk.Frame(toolbar,width=32,height=32)
    slot.pack(side=side,padx=(gap,2),pady=2)
    button=ttk.Button(slot,style='SquareToolbar.TButton',takefocus=True,command=action,
                      image=(images[0],'disabled',images[1],'pressed',images[2],'active',images[3],'selected',images[3]),
                      state='normal' if action else 'disabled')
    button.place(x=0,y=0,width=32,height=32)
    labels=('New library','Open','Save','Undo','Cut','Copy','Insert copied rows',
            'Replace with copied rows','Delete','Open manual','Original size (X1)','Double size (X2)')
    add_tooltip(button,labels[index])
    return button

def add_tooltip(widget,text):
    pending=None
    popup=None
    def hide(event=None):
        nonlocal pending,popup
        if pending is not None:
            widget.after_cancel(pending)
            pending=None
        if popup is not None:
            popup.destroy()
            popup=None
    def show():
        nonlocal popup,pending
        pending=None
        popup=tk.Toplevel(widget)
        popup.withdraw()
        popup.overrideredirect(True)
        tk.Label(popup,text=text,background='#202934',foreground='white',
                 borderwidth=1,relief='solid',padx=6,pady=3).pack()
        popup.update_idletasks()
        x=min(widget.winfo_rootx(),widget.winfo_screenwidth()-popup.winfo_reqwidth())
        y=widget.winfo_rooty()+widget.winfo_height()+3
        if y+popup.winfo_reqheight()>widget.winfo_screenheight():
            y=widget.winfo_rooty()-popup.winfo_reqheight()-3
        popup.geometry(f'+{max(0,x)}+{max(0,y)}')
        popup.deiconify()
    def enter(event):
        nonlocal pending
        hide()
        pending=widget.after(450,show)
    widget.bind('<Enter>',enter,add='+')
    for event in ('<Leave>','<ButtonPress>','<Unmap>','<Destroy>'):
        widget.bind(event,hide,add='+')

def show_about(root, mode):
    name = 'Fantom-X ' + mode
    if sys.platform=='darwin':
        panel=tk.Toplevel(root)
        panel.title('About '+name)
        panel.transient(root)
        panel.resizable(False,False)
        body=ttk.Frame(panel,padding=20)
        body.pack()
        panel.logo=tk.PhotoImage(master=panel,file=ROOT/'icons'/(name+'-mac.png'))
        ttk.Label(body,image=panel.logo).pack()
        ttk.Label(body,text=name).pack(pady=(8,2))
        ttk.Label(body,text='Python edition').pack()
        ttk.Label(body,text='Original software version '+ORIGINAL_VERSIONS[mode]).pack()
        ttk.Button(body,text='OK',command=panel.destroy).pack(pady=(12,0))
        panel.bind('<Escape>',lambda event:panel.destroy())
        panel.bind('<Return>',lambda event:panel.destroy())
        return
    messagebox.showinfo('About ' + name, name + '\nPython edition\nOriginal software version ' +
                        ORIGINAL_VERSIONS[mode], parent=root)

def open_manual(root, mode):
    path = ROOT / 'manuals' / f'Fantom-X {mode} Manual.pdf'
    try:
        if not path.is_file():
            raise FileNotFoundError(path)
        if sys.platform == 'win32':
            os.startfile(str(path))
        else:
            subprocess.run(['open' if sys.platform == 'darwin' else 'xdg-open', str(path)], check=True)
    except (OSError, subprocess.CalledProcessError) as error:
        messagebox.showerror('Open manual', str(error), parent=root)

def menus(root,resource,commands):
    mode=next(name for name in ORIGINAL_VERSIONS if name.replace(' ','') in resource)
    name='Fantom-X '+mode
    commands={**commands, name+' Manual':lambda:open_manual(root,mode),
              'About '+name+'...':lambda:show_about(root,mode)}
    def fill(menu,items,path=()):
        for label,children in items:
            if sys.platform=='darwin' and label=='About '+name+'...':continue
            if children:
                sub=tk.Menu(menu,tearoff=False);menu.add_cascade(label=label,menu=sub);fill(sub,children,path+(label,))
            elif not label:menu.add_separator()
            else:
                action=commands.get(path+(label,),commands.get(label))
                menu.add_command(label=label,command=action,state='normal' if action else 'disabled')
    bar=tk.Menu(root)
    if sys.platform=='darwin':
        appmenu=tk.Menu(bar,name='apple',tearoff=False)
        bar.add_cascade(menu=appmenu)
        appmenu.add_command(label='About '+name,command=lambda:show_about(root,mode))
        root.tk.createcommand('tkAboutDialog',lambda:show_about(root._root(),mode))
    fill(bar,json.loads((ROOT/'menus.json').read_text())[resource])
    root.configure(menu=bar)
    return bar

def dialog(parent,resource,widgets):
    data=json.loads((ROOT/'dialogs.json').read_text())[str(resource)]
    # Map original dialog units to logical pixels. Keep the list expandable.
    sx,sy=2,2
    parent.configure(width=data['w']*sx,height=data['h']*sy)
    for item in data['items']:
        id=item['id'];label=str(item['label']).replace('&','')
        if resource==4098 and id==4117:label='Image'
        if resource==4111 and id in (4294967295,4265,4267,4268,4269,4270,4271,4272):
            continue
        widget=widgets.get(id);cls=item['cls']
        if widget is None:
            if cls==130:widget=ttk.Label(parent,text=label)
            elif cls==128 and item['style']&15==7:widget=ttk.LabelFrame(parent,text=label)
            else:continue
        x,y,w,h=[item[k] for k in ('x','y','w','h')]
        right_aligned=resource==4136 and id in (4294967295,4265)
        if right_aligned:
            x=-80
        if cls in ('ComboBoxEx32',133):h=14
        widget.place(relx=1 if right_aligned else 0,x=x*sx,y=y*sy,width=max(w*sx,widget.winfo_reqwidth()) if cls==130 else w*sx,height=max(h*sy,widget.winfo_reqheight()) if cls==130 else h*sy)
        if isinstance(widget,ttk.LabelFrame):widget.lower()
    if resource==4111:
        left=10
        for title,all_id,selected_id in [('Read',4267,4268),('Write',4269,4270)]:
            group=ttk.LabelFrame(parent,text=title,padding=(5,0,5,3))
            group.place(x=left,y=3)
            for column,button_id in enumerate((all_id,selected_id)):
                widgets[button_id].grid(in_=group,row=0,column=column,padx=2)
                widgets[button_id].lift()
            parent.update_idletasks()
            left+=group.winfo_reqwidth()+8
        root=parent.winfo_toplevel()
        root.minsize(max(root.minsize()[0],left+165),root.minsize()[1])
        mode=widgets[4265]
        label=ttk.Label(parent,text='Mode:')
        def align_mode(event=None):
            button=widgets[4269]
            middle=button.winfo_rooty()-parent.winfo_rooty()+button.winfo_height()/2
            top=round(middle-mode.winfo_reqheight()/2)
            mode.place(relx=1,x=-160,y=top,width=150)
            label.place(relx=1,x=-160,y=top-2,anchor='sw')
        widgets[4269].bind('<Configure>',align_mode,add='+')
        parent.after_idle(align_mode)
