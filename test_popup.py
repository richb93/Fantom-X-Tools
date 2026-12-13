"""Traverse all sound menu entries and check their targets without a MIDI device."""
from unittest.mock import Mock,patch
from editor_sounds import selector,presets,user_codes

class Menu:
    def __init__(self,*args,**kwargs):
        self.items=[]
        self.post=lambda:None
    def configure(self,postcommand):self.post=postcommand
    def add_cascade(self,label,menu):self.items.append(menu)
    def add_command(self,label,command,**kwargs):
        if label!='Read USER names':self.items.append(command)
    def add_separator(self):pass
    def index(self,key):return len(self.items)-1 if self.items else None
    def tk_popup(self,x,y):assert (x,y)==(400,201)
    def grab_release(self):pass
    def destroy(self):self.items.clear()
    def traverse(self):
        self.post()
        self.post()
        for item in self.items:
            if isinstance(item,Menu):item.traverse()
            else:item()

if __name__=='__main__':
    with patch('editor_sounds.tk.Menu',Menu):
        e=Mock()
        e.sound_popup=None
        e.owner.user_names={}
        for part,kinds in [(None,(1,)),(16,(0,2))]:
            e.choose_sound.reset_mock()
            selector(e,part is None,part,False,(400,201))
            assert not e.choose_sound.called
            e.sound_popup.traverse()
            calls=[call.args for call in e.choose_sound.call_args_list]
            expected=[(part,k,c,n,t) for k,c,n,t in presets() if k in kinds]
            expected.extend((part,k,c,'',0) for k,c,_ in user_codes(kinds))
            assert sorted(calls)==sorted(expected)
            print(len(calls),'menu targets passed')
