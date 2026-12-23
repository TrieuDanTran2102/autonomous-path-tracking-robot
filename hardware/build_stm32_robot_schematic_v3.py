"""Create a two-sided KiCad schematic with the STM32 board's two 48-pin headers."""
from pathlib import Path
from uuid import uuid4

q=lambda x:'"'+str(x).replace('"','\\"')+'"'
u=lambda:str(uuid4())
g=lambda x:round(round(x/1.27)*1.27,2)
RID=u(); P=5.08; LIB='RobotModuleV3'; PROJECT='robot-stm32-modules-v3'

# J2/J3 pin order from the header image in schematic.docx; physical board verification pending.
J2=['5V']*4+['3V3']*4+['GND']*2+['PE2','PE3','PE4','PE5','PE6','PC15','PC0','PC1','PC2','PC3','VREF-','VREF+','PA0','PA1','PA2','PA3','PA4','PA5','PA6','PA7','PC4','PC5','PB0','PB1','PE7','PE8','PE9','PE10','PE11','PE12','PE13','PE14','PE15','PB10','PB11','PB12','PB13','PB14']
J3=['3V3']*4+['BOOT0','BOOT1','NC','NC','GND','GND','PE1','PE0','PB9','PB8','PB7','PB6','PB5','PB3','PD7','PD6','PD5','PD4','PD3','PD2','PD1','PD0','PC12','PC11','PC10','PA15','PA12','PA11','PA10','PA9','PA8','PC9','PC8','PC7','PC6','PD15','PD14','PD13','PD12','PD11','PD10','PD9','PD8','PB15']
assert len(J2)==len(J3)==48
def hp(seq):
 def net(n): return {'5V':'5V_BOARD','3V3':'3V3_BOARD'}.get(n,n)
 return ([(n,i,net(n)) for i,n in enumerate(seq,1) if i%2],[(n,i,net(n)) for i,n in enumerate(seq,1) if i%2==0])
parts=[
 ('PACK3','3S 18650',90,85,[('PACK+',1,'VBAT_3S'),('PACK-',2,'GND')],[]),
 ('BUCK5','LM2596 5V',90,155,[('IN+',1,'VBAT_3S'),('IN-',2,'GND')],[('OUT+',3,'5V_BOARD'),('OUT-',4,'GND')]),
 ('BUCK6','LM2596 6V',90,220,[('IN+',1,'VBAT_3S'),('IN-',2,'GND')],[('OUT+',3,'6V_MOTOR'),('OUT-',4,'GND')]),
 ('PACK2','2S 18650 PI',90,290,[('PACK+',1,'VBAT_2S'),('PACK-',2,'GND')],[]),
 ('PIREG','PI 5V REGULATOR TBD',90,355,[('IN+',1,'VBAT_2S'),('IN-',2,'GND')],[('OUT+',3,'5V_PI'),('OUT-',4,'GND')]),
 ('STMJ2','STM32F407 J2 2x24',315,175,*hp(J2)),
 ('STMJ3','STM32F407 J3 2x24',475,175,*hp(J3)),
 ('DRVL','DRV8833 LEFT 1x08',600,105,[('NC',1,None),('AIN2',2,'PA7'),('AIN1',3,'PE11'),('STBY',4,'PD5'),('BIN1',5,'PE14'),('BIN2',6,'PB1'),('NC',7,None),('GND',8,'GND')],[]),
 ('DRVR','DRV8833 RIGHT 1x08',725,105,[],[('VM',1,'6V_MOTOR'),('NC',2,None),('GND',3,'GND'),('AO1',4,'RL_M1'),('AO2',5,'RL_M2'),('BO2',6,'RR_M2'),('BO1',7,'RR_M1'),('GND',8,'GND')]),
 ('TBL','TB6612FNG LEFT 1x08',600,245,[('VM',1,'6V_MOTOR'),('VCC',2,'3V3_BOARD'),('GND',3,'GND'),('AO1',4,'FL_M1'),('AO2',5,'FL_M2'),('BO2',6,'FR_M2'),('BO1',7,'FR_M1'),('GND',8,'GND')],[]),
 ('TBR','TB6612FNG RIGHT 1x08',725,245,[],[('PWMA',1,'3V3_BOARD'),('AIN2',2,'PA6'),('AIN1',3,'PE9'),('STBY',4,'PD5'),('BIN1',5,'PE13'),('BIN2',6,'PB0'),('PWMB',7,'3V3_BOARD'),('GND',8,'GND')]),
 ('FL','FRONT LEFT MOTOR',585,365,[('M+',1,'FL_M1'),('M-',2,'FL_M2')],[]),
 ('FR','FRONT RIGHT MOTOR',725,365,[('M+',1,'FR_M1'),('M-',2,'FR_M2')],[]),
 ('RL','REAR LEFT + ENCODER',585,435,[('M+',1,'RL_M1'),('M-',2,'RL_M2'),('VCC*',3,'3V3_BOARD'),('GND',4,'GND'),('A',5,'PA0'),('B',6,'PA1')],[]),
 ('RR','REAR RIGHT + ENCODER',725,435,[('M+',1,'RR_M1'),('M-',2,'RR_M2'),('VCC*',3,'3V3_BOARD'),('GND',4,'GND'),('A',5,'PD12'),('B',6,'PD13')],[]),
 ('PIUART','PI 4 UART 3-PIN',325,435,[('PI RX GPIO15',1,'PB10'),('PI TX GPIO14',2,'PB11'),('GND',3,'GND')],[]),
 ('PIPWR','PI 4 POWER',450,435,[('5V',1,'5V_PI'),('GND',2,'GND')],[]),
 ('CH340','CH340 DEBUG',325,485,[('RX',1,'PA9'),('TX',2,'PA10'),('GND',3,'GND')],[]),
 ('TOF1','TOF400C VL53L1X #1',85,455,[('VIN*',1,'3V3_BOARD'),('GND',2,'GND'),('SDA',3,'PB9'),('SCL',4,'PB8'),('INT',5,None),('SHUT',6,'PD0')],[]),
 ('TOF2','TOF400C VL53L1X #2',190,455,[('VIN*',1,'3V3_BOARD'),('GND',2,'GND'),('SDA',3,'PB9'),('SCL',4,'PB8'),('INT',5,None),('SHUT',6,'PD1')],[]),
]
from collections import Counter
net_count=Counter(net for _,_,_,_,l,r in parts for _,_,net in l+r if net)
def dims(l,r): return 60,g((max(len(l),len(r))+1)*P)
def pin(n,i,side,row,w,h):
 x=g((-w/2-5.08) if side=='L' else (w/2+5.08)); y=g(h/2-P*(row+1)); a=0 if side=='L' else 180
 return f'(pin passive line (at {x} {y} {a}) (length 5.08) (name {q(n)} (effects (font (size 1.27 1.27)))) (number {q(i)} (effects (font (size 1.27 1.27)))))'
def lib(p):
 key,val,_,_,l,r=p;w,h=dims(l,r)
 pins=' '.join(pin(n,i,'L',j,w,h) for j,(n,i,_) in enumerate(l))+' '+' '.join(pin(n,i,'R',j,w,h) for j,(n,i,_) in enumerate(r))
 return f'''(symbol "{LIB}:{key}" (pin_names (offset 1.016)) (in_bom yes) (on_board yes)
 (property "Reference" "J" (at 0 {g(h/2+7.62)} 0) (effects (font (size 1.27 1.27))))
 (property "Value" {q(val)} (at 0 {g(-h/2-7.62)} 0) (effects (font (size 1.27 1.27))))
 (symbol "{key}_0_1" (rectangle (start {g(-w/2)} {g(h/2)}) (end {g(w/2)} {g(-h/2)}) (stroke (width 0.254) (type default)) (fill (type background))))
 (symbol "{key}_1_1" {pins}))'''
def inst(p,ref):
 key,val,x0,y0,l,r=p;x=g(x0);y=g(y0);w,h=dims(l,r);text=[]
 for side,arr in [('L',l),('R',r)]:
  for row,(_,num,net) in enumerate(arr):
   px=g(x+((-w/2-5.08) if side=='L' else (w/2+5.08)))
   py=g(y-g(h/2-P*(row+1)))
   if not net or net_count[net]<2:
    text.append(f'(no_connect (at {px} {py}) (uuid {q(u())}))')
    continue
   ex=g(px+(-7.62 if side=='L' else 7.62))
   text.append(f'(wire (pts (xy {px} {py}) (xy {ex} {py})) (stroke (width 0) (type default)) (uuid {q(u())}))')
   text.append(f'(label {q(net)} (at {ex} {py} 0) (effects (font (size 1 1)) (justify left bottom)) (uuid {q(u())}))')
 pids=' '.join(f'(pin {q(i)} (uuid {q(u())}))' for _,i,_ in l+r)
 fp='Connector_PinSocket_2.54mm:PinSocket_2x24_P2.54mm_Vertical' if key in ('STMJ2','STMJ3') else ('Connector_PinSocket_2.54mm:PinSocket_1x08_P2.54mm_Vertical' if key in ('DRVL','DRVR','TBL','TBR') else '')
 body=f'''(symbol (lib_id "{LIB}:{key}") (at {x} {y} 0) (unit 1) (in_bom yes) (on_board yes) (dnp no)
 (uuid {q(u())}) (property "Reference" {q(ref)} (at {x} {g(y-h/2-7.62)} 0) (effects (font (size 1.27 1.27))))
 (property "Value" {q(val)} (at {x} {g(y+h/2+7.62)} 0) (effects (font (size 1.27 1.27))))
 (property "Footprint" {q(fp)} (at {x} {y} 0) (effects (font (size 1.27 1.27)) (hide yes)))
 {pids} (instances (project {q(PROJECT)} (path {q('/'+RID)} (reference {q(ref)}) (unit 1)))))'''
 return body+'\n'+'\n'.join(text)
def note(s,x,y):return f'(text {q(s)} (at {g(x)} {g(y)} 0) (effects (font (size 1.5 1.5)) (justify left bottom)) (uuid {q(u())}))'
def frame(s,x1,y1,x2,y2):
 pts=' '.join(f'(xy {g(x)} {g(y)})' for x,y in [(x1,y1),(x2,y1),(x2,y2),(x1,y2),(x1,y1)])
 return f'(polyline (pts {pts}) (stroke (width 0.254) (type dash)) (fill (type none)) (uuid {q(u())})) '+note(s,x1+3,y1+7)
frames=' '.join([frame('POWER: BATTERY AND BUCKS',25,30,180,395),frame('MCU: STM32F407 BOARD HEADERS',245,30,530,325),frame('MOTOR DRIVERS + 4 MOTORS',545,30,815,515),frame('SENSORS AND INTERFACES',25,405,530,515)])
notes=' '.join([note('DRAFT: Verify board header orientation, module pin order and connector footprints before PCB layout.',35,540),note('Pi 2S pack needs a regulated 5 V supply; regulator type/rating is unresolved.',35,550),note('ToF/encoder VIN 3V3 and PD0/PD1 SHUT are provisional. ToF firmware is not implemented.',35,560),note('GND is shared for UART and signals. Check battery, fuse, switch and motor current ratings.',35,570)])
refs={'PACK3':'J1','BUCK5':'J2','BUCK6':'J3','PACK2':'J4','PIREG':'J5','STMJ2':'J6','STMJ3':'J7','DRVL':'J8','DRVR':'J19','TBL':'J9','TBR':'J20','FL':'J10','FR':'J11','RL':'J12','RR':'J13','PIUART':'J14','PIPWR':'J15','CH340':'J16','TOF1':'J17','TOF2':'J18'}
sch=f'''(kicad_sch (version 20250114) (generator "eeschema") (generator_version "10.0") (uuid {q(RID)})
 (paper "A1") (title_block (title "STM32F407 four-wheel robot module schematic") (rev "DRAFT 0.3"))
 (lib_symbols {' '.join(lib(p) for p in parts)}) {frames} {' '.join(inst(p,refs[p[0]]) for p in parts)} {notes} (embedded_fonts no))'''
Path(PROJECT+'.kicad_sch').write_text(sch,encoding='utf-8')
symbols=' '.join(lib(p).replace('"'+LIB+':'+p[0]+'"','"'+p[0]+'"',1) for p in parts)
Path(LIB+'.kicad_sym').write_text('(kicad_symbol_lib (version 20231120) (generator "kicad_symbol_editor") '+symbols+')',encoding='utf-8')
print(PROJECT+'.kicad_sch')
