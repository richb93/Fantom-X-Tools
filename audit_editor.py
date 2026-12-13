"""Inventory every XML button definition, including conditional and repeated panels."""
import csv
from collections import Counter
from skin_editor import Layout,fields,readable_name,ROOT

def audit():
    layout=Layout()
    rows=[]
    for label,action in [('Open','Open an Editor document or SysEx dump'),('Save','Save the current Editor document'),('Help','Open the Editor manual'),('X1','Restore original size'),('X2','Double all panel sizes')]:
        rows.append(('Toolbar','',label,'',action,'Handler present',''))
    for panel in layout.panels.values():
        for node in panel.findall('control'):
            control=fields(node)
            kind=control['type']
            if 'Button' not in kind and not control.get('function'):continue
            ref=control.get('valueRef',control.get('activeValueRef',''))
            fun=control.get('function','')
            arg=control.get('arguments',control.get('partId',''))
            state='Handler present'
            if fun:
                desc={'SelectPatch':'Choose a patch or rhythm set for the specified part',
                      'SelectPatchByCategory':'Browse patches grouped by category',
                      'SelectPerformance':'Choose a performance',
                      'SelectRhythmKey':'Select a rhythm key for editing',
                      'Read':'Read the current temporary sound buffer'}.get(fun)
                if not desc:
                    desc=readable_name(fun)
                    state='Missing action'
            elif ref=='vs.control.mode':
                desc='Switch the Editor and Fantom to '+('Patch' if control.get('onValue')=='1' else 'Performance')
            elif ref=='vs.control.partId':
                desc='Edit the '+('keyboard' if control.get('onValue')=='16' else 'pad')+' part'
            elif kind=='fantomXEditPartButton':desc='Open the part patch or rhythm editor'
            elif kind=='fantomXSoloPartButton':desc='Toggle solo on the specified part'
            elif kind=='xvToneSelectButton':desc='Choose tone '+control.get('id','')
            elif kind=='fantomXPreviewButton':desc='Toggle phrase or sample preview'
            elif kind=='incrementButton':desc='Change '+readable_name(ref)+' by '+control.get('deltaValue','1')
            elif kind=='latchButton':
                desc='Toggle '+readable_name(ref)
                if ref.startswith('vs.'):desc+=' in the Editor'
            else:
                desc=readable_name(kind.replace('fantomX',''))+' '+control.get('deltaValue','')
                state='Missing action'
            if ref.startswith('fa.utility.sample') or ref.startswith('vs.sampleEdit.') and 'modify' in ref:
                if state!='Missing action':state='Partial sample support'
            if '$' in ref and state=='Handler present':state='Template handler, binding varies'
            rows.append((panel.findtext('type'),control.get('position',''),kind,fun or ref,desc,state,arg))
    with (ROOT.parent/'Editor-Button-Audit.csv').open('w',encoding='utf-8-sig',newline='') as out:
        writer=csv.writer(out)
        writer.writerow(['Original panel','Local x,y','Control','Action or parameter','Intended behaviour','Source audit (not hardware tested)','Part or arguments'])
        writer.writerows(rows)
    print(len(rows),Counter(row[5] for row in rows))
if __name__=='__main__':audit()
