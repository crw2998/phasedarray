//! A4 schematic source. Board placement/routing is maintained separately.
use std::path::PathBuf;
use trailcam_gen::builder::*;
use kicad_sch::{ElectricalPinType as E,SpinStyle};
const R:&str="Resistor_SMD:R_0402_1005Metric";
const C:&str="Capacitor_SMD:C_0402_1005Metric";
fn xy(p:Vector2I)->(f64,f64){(p.x as f64/10000.,p.y as f64/10000.)}
fn stub(b:&mut Builder,p:Vector2I,name:&str,dx:f64){let(x,y)=xy(p);let q=at(x+dx,y);b.wire(p,q);b.label(q,name);}
fn rail(b:&mut Builder,p:Vector2I,name:&str){if name=="VSYS"{let q=b.pin_stub(p,7.62);let spin=if q.x<p.x{SpinStyle::Left}else{SpinStyle::Right};b.glabel_at(q,name,spin,LabelFlagShape::Bidi);}else{b.power_on_pin_len(name,p,7.62);}}
fn rail_len(b:&mut Builder,p:Vector2I,name:&str,len:f64){if name=="VSYS"{let q=b.pin_stub(p,len);let spin=if q.x<p.x{SpinStyle::Left}else{SpinStyle::Right};b.glabel_at(q,name,spin,LabelFlagShape::Bidi);}else{b.power_on_pin_len(name,p,len);}}
fn part(b:&mut Builder,lib:&str,rf:&str,val:&str,fp:&str,x:f64,y:f64,rot:Rot,mpn:&str)->Sym {
 let fp=if ["0603WAF2941T5E","0603WAF5603T5E"].contains(&mpn){"Resistor_SMD:R_0603_1608Metric"}else{fp};
 let code=match mpn{"0402WGF4992TCE"=>"C25897","0402WGF1003TCE"=>"C25741","0402WGF1002TCE"=>"C25744","0402WGF1004TCE"=>"C26083","0402WGF5101TCE"=>"C25905","0402WGF220JTCE"=>"C25092","0402WGF1001TCE"=>"C11702","0402WGF2201TCE"=>"C25879","CL05B104KO5NNNC"=>"C1525","CL05A105KA5NQNC"=>"C52923","CL05A475MO5NUNC"=>"C318563","CL21A226MAQNNNE"=>"C45783","CC0603KRX7R0BB472"=>"C115052","CTL0603FGR3T"=>"C5579781","0603WAF2941T5E"=>"C22909","0603WAF5603T5E"=>"C23203",_=>""};
 let spec=Place::real(lib,rf,val,fp,x,y).rot(rot).field("MPN",mpn);let spec=if code.is_empty(){spec}else{spec.field("LCSC",code)};b.place_with(spec.fields_beside(Side::Right))
}
fn resistor(b:&mut Builder,rf:&str,val:&str,mpn:&str,x:f64,y:f64)->Sym{part(b,"Device:R",rf,val,R,x,y,Rot::R0,mpn)}
fn cap(b:&mut Builder,rf:&str,val:&str,mpn:&str,fp:&str,x:f64,y:f64,net:&str)->Sym{
 let s=part(b,"Device:C",rf,val,fp,x,y,Rot::R0,mpn);rail(b,s.pin("1"),net);rail(b,s.pin("2"),"GND");s
}
fn tp(b:&mut Builder,rf:&str,name:&str,x:f64,y:f64)->Sym{
 let t=b.place_with(Place::real("Connector:TestPoint",rf,name,"TestPoint:TestPoint_Pad_D1.0mm",x,y).ref_at(0.,-5.08).no_bom(true));if let Some(kicad_sch::SchItem::Symbol(q))=b.file.items.last_mut(){if let Some(f)=q.field_mut(kicad_sch::FieldT::Value){f.text.visible=false;}}t
}
fn test(b:&mut Builder,rf:&str,name:&str,x:f64,y:f64){let t=tp(b,rf,name,x,y);if ["GND","VBUS","+BATT","VSYS","+3V3"].contains(&name){rail(b,t.pin("1"),name);}else{stub(b,t.pin("1"),name,7.62);}}
fn note(b:&mut Builder,x:f64,y:f64,text:&str){b.text(at(x,y),text);if let Some(kicad_sch::SchItem::Text(t))=b.file.items.last_mut(){t.text.attrs.halign=kicad_eda::GrTextHAlign::Left;}}
fn hp(b:&mut Builder,name:&str,x:f64,y:f64,output:bool){let p=at(x,y);b.hier_label(p,name,if output{LabelFlagShape::Output}else{LabelFlagShape::Input});stub(b,p,name,12.7);}
fn flag(b:&mut Builder,rf:&str,net:&str,x:f64,y:f64){let s=b.place_real("power:PWR_FLAG",rf,"PWR_FLAG","",x,y);b.power_at(net,s.pin("1"));}
fn defs(b:&mut Builder){
 b.with_lib_name("CalSource");
 for l in ["Device","power","Connector","Connector_Generic","Switch","Transistor_FET","Power_Protection"]{b.load_lib(l,&format!("/usr/share/kicad/symbols/{l}.kicad_sym"));}
 let mut pins=vec![Pin::new("3","3V3",0.,-43.18,Side::Top,E::PowerIn),Pin::new("8","EN",-35.56,-30.48,Side::Left,E::Input)];
 for(n,name,y)in[("12","GPIO0 / CC1_ADC",-22.86),("13","GPIO1 / CC2_ADC",-17.78),("5","GPIO2 / STRAP",-12.7),("6","GPIO3 / VBAT_ADC",-7.62),("18","GPIO4 / USB_500",-2.54),("22","GPIO8 / STRAP",7.62),("23","GPIO9 / BOOT",12.7),("30","GPIO20 / PGOOD_N",22.86),("31","GPIO21 / TXD0",27.94)]{pins.push(Pin::new(n,name,-35.56,y,Side::Left,E::Bidi));}
 for(n,name,y)in[("19","GPIO5 / BCLK",-22.86),("20","GPIO6 / LRCLK",-15.24),("21","GPIO7 / DIN",-7.62),("16","GPIO10 / AMP_EN",0.),("26","GPIO18 / USB_D-",15.24),("27","GPIO19 / USB_D+",22.86)]{pins.push(Pin::new(n,name,35.56,y,Side::Right,E::Bidi));}
 // All module grounds including EP49. Stacked pins are explicit in netlist.
 for n in ["1","2","11","14","36","37","38","39","40","41","42","43","44","45","46","47","48","49","50","51","52","53"]{pins.push(Pin::new(n,"GND",0.,43.18,Side::Bottom,if n=="1"{E::PowerIn}else{E::Passive}));}
 for(i,n)in["4","7","9","10","15","17","24","25","28","29","32","33","34","35"].iter().enumerate(){pins.push(Pin::new(n,"NC",-27.94+i as f64*3.81,35.56,Side::Bottom,E::Nc));}
 b.define("ESP32C3","ESP32-C3-MINI-1-N4","U",&pins,vec![rect_filled(-30.48,-35.56,30.48,35.56)]);
 b.define("BUCKBOOST","TPS631000DRLR","U",&[
 Pin::new("4","VIN",-25.4,-10.16,Side::Left,E::PowerIn),Pin::new("5","EN",-25.4,5.08,Side::Left,E::Input),Pin::new("6","MODE",-25.4,12.7,Side::Left,E::Input),
 Pin::new("3","LX1",-5.08,-25.4,Side::Top,E::Passive),Pin::new("2","LX2",5.08,-25.4,Side::Top,E::Passive),Pin::new("1","VOUT",25.4,-10.16,Side::Right,E::PowerOut),Pin::new("8","FB",25.4,10.16,Side::Right,E::Input),Pin::new("7","GND",0.,25.4,Side::Bottom,E::PowerIn)],vec![rect_filled(-20.32,-20.32,20.32,20.32)]);
 b.define("AMP","MAX98357AETE+T","U",&[
 Pin::new("16","BCLK",-25.4,-12.7,Side::Left,E::Input),Pin::new("14","LRCLK",-25.4,-5.08,Side::Left,E::Input),Pin::new("1","DIN",-25.4,2.54,Side::Left,E::Input),Pin::new("4","SD_MODE",-25.4,15.24,Side::Left,E::Input),
 Pin::new("7","VDD",-2.54,-30.48,Side::Top,E::PowerIn),Pin::new("8","VDD",2.54,-30.48,Side::Top,E::Passive),Pin::new("2","GAIN_SLOT",25.4,20.32,Side::Right,E::Input),
 Pin::new("9","OUTP",25.4,-7.62,Side::Right,E::Output),Pin::new("10","OUTN",25.4,2.54,Side::Right,E::Output),Pin::new("3","GND",-7.62,30.48,Side::Bottom,E::PowerIn),Pin::new("11","GND",-2.54,30.48,Side::Bottom,E::Passive),Pin::new("15","GND",2.54,30.48,Side::Bottom,E::Passive),Pin::new("17","EP",7.62,30.48,Side::Bottom,E::Passive),
 Pin::new("5","NC",25.4,30.48,Side::Right,E::Nc),Pin::new("6","NC",25.4,35.56,Side::Right,E::Nc),Pin::new("12","NC",25.4,40.64,Side::Right,E::Nc),Pin::new("13","NC",25.4,45.72,Side::Right,E::Nc)],vec![rect_filled(-20.32,-25.4,20.32,25.4)]);
 b.define("CHARGER","BQ24072TRGTR","U",&[
 Pin::new("13","IN",-25.4,-15.24,Side::Left,E::PowerIn),Pin::new("6","EN1",-25.4,-5.08,Side::Left,E::Input),Pin::new("5","EN2",-25.4,2.54,Side::Left,E::Input),Pin::new("4","/CE",-25.4,10.16,Side::Left,E::Input),Pin::new("15","TD",-25.4,17.78,Side::Left,E::Input),
 Pin::new("2","BAT",25.4,-15.24,Side::Right,E::PowerOut),Pin::new("3","BAT",25.4,-15.24,Side::Right,E::Passive),Pin::new("10","OUT",25.4,-5.08,Side::Right,E::PowerOut),Pin::new("11","OUT",25.4,-5.08,Side::Right,E::Passive),Pin::new("7","/PGOOD",25.4,7.62,Side::Right,E::OpenCollector),Pin::new("9","/CHG",25.4,17.78,Side::Right,E::OpenCollector),
 Pin::new("16","ISET",-15.24,35.56,Side::Bottom,E::Passive),Pin::new("12","ILIM",-5.08,35.56,Side::Bottom,E::Passive),Pin::new("14","TMR",5.08,35.56,Side::Bottom,E::Passive),Pin::new("1","TS",15.24,35.56,Side::Bottom,E::Input),Pin::new("8","VSS",-5.08,-35.56,Side::Top,E::PowerIn),Pin::new("17","EP",5.08,-35.56,Side::Top,E::Passive)],vec![rect_filled(-20.32,-27.94,20.32,27.94)]);
 b.define("AMP_GATE","SN74LVC1G97DBVR","U",&[
 Pin::new("3","IN0",-15.24,-2.54,Side::Left,E::Input).with_len(5.08),Pin::new("6","IN2",-15.24,2.54,Side::Left,E::Input).with_len(5.08),Pin::new("1","IN1=0",-5.08,15.24,Side::Bottom,E::Input).with_len(5.08),Pin::new("2","GND",5.08,15.24,Side::Bottom,E::PowerIn).with_len(5.08),Pin::new("5","VCC",0.,-15.24,Side::Top,E::PowerIn).with_len(5.08),Pin::new("4","Y",15.24,0.,Side::Right,E::Output).with_len(5.08)],vec![rect_filled(-10.16,-10.16,10.16,10.16)]);
 b.define("UVLO","TPS3839G33DBZR","U",&[Pin::new("3","VDD",0.,-12.7,Side::Top,E::PowerIn),Pin::new("1","GND",0.,12.7,Side::Bottom,E::PowerIn),Pin::new("2","/RESET",15.24,0.,Side::Right,E::Output)],vec![rect_filled(-10.16,-7.62,10.16,7.62)]);

 let mut usb=vec![];
 for n in["A4","A9","B4","B9"]{usb.push(Pin::new(n,"VBUS",0.,-30.48,Side::Top,E::Passive));}
 for n in["A1","A12","B1","B12","S1"]{usb.push(Pin::new(n,"GND / SHIELD",0.,30.48,Side::Bottom,E::Passive));}
 for(n,name,y)in[("A5","CC1",-17.78),("B5","CC2",-10.16),("A6","D+",0.),("B6","D+",0.),("A7","D-",7.62),("B7","D-",7.62),("A8","SBU1",17.78),("B8","SBU2",22.86)]{usb.push(Pin::new(n,name,20.32,y,Side::Right,E::Passive));}
 b.define("USBC","TYPE-C-31-M-12","J",&usb,vec![rect_filled(-12.7,-25.4,15.24,25.4)]);
 b.define("ESD4","SRV05-4.TCT","D",&[
 Pin::new("1","USB_DP",-20.32,-7.62,Side::Left,E::Passive),Pin::new("3","USB_DN",-20.32,7.62,Side::Left,E::Passive),Pin::new("4","CC1",20.32,-7.62,Side::Right,E::Passive),Pin::new("6","CC2",20.32,7.62,Side::Right,E::Passive),Pin::new("5","REF / VBUS",0.,-20.32,Side::Top,E::Passive),Pin::new("2","GND",0.,20.32,Side::Bottom,E::Passive)],vec![rect_filled(-15.24,-15.24,15.24,15.24)]);

}
fn radio(s:&mut Builder){
 note(s,25.4,20.32,"ESP32-C3: live Wi-Fi / BLE stream; native USB flashing");
 let u=s.place_with(Place::part("ESP32C3","U1","ESP32-C3-MINI-1-N4","CalSource:ESP32-C3-MINI-1",121.92,96.52).field("MPN","ESP32-C3-MINI-1-N4").datasheet("https://documentation.espressif.com/esp32-c3-mini-1_datasheet_en.html").ref_at(50.8,-48.26).value_at(50.8,-43.18));
 rail(s,u.pin("3"),"+3V3");rail(s,u.pin("1"),"GND");
 for n in["4","7","9","10","15","17","24","25","28","29","32","33","34","35"]{s.no_connect(u.pin(n));}
 for(n,name)in[("12","CC1_ADC"),("13","CC2_ADC"),("6","VBAT_ADC"),("18","USB_500"),("30","PGOOD_N"),("31","UART_TX"),("8","MCU_EN"),("5","STRAP2"),("22","STRAP8"),("23","BOOT")]{stub(s,u.pin(n),name,-10.16);}
 for(n,name)in[("19","BCLK"),("20","LRCLK"),("21","DIN"),("16","AMP_EN"),("26","USB_DN"),("27","USB_DP")]{stub(s,u.pin(n),name,10.16);}
 cap(s,"C11","10u / 25V","CL21A106KAYNNNE","Capacitor_SMD:C_0805_2012Metric",35.56,55.88,"+3V3");cap(s,"C12","100n / 16V","CL05B104KO5NNNC",C,60.96,55.88,"+3V3");
 for(rf,net,x)in[("R11","MCU_EN",35.56),("R12","STRAP2",66.04),("R13","STRAP8",96.52),("R14","BOOT",127.)]{let r=resistor(s,rf,"10k / 1%","0402WGF1002TCE",x,177.8);rail(s,r.pin("1"),"+3V3");let(px,py)=xy(r.pin("2"));s.wires(&[r.pin("2"),at(px,py+5.08),at(px+7.62,py+5.08)]);s.label(at(px+7.62,py+5.08),net);}
 let c=part(s,"Device:C","C13","1u / 25V",C,162.56,177.8,Rot::R0,"CL05A105KA5NQNC");stub(s,c.pin("1"),"MCU_EN",7.62);rail(s,c.pin("2"),"GND");
 for(rf,net,val,x)in[("S2","MCU_EN","RESET",198.12),("S3","BOOT","BOOT",238.76)]{let sw=part(s,"Switch:SW_Push",rf,val,"CalSource:TS-1187A-B-A-B",x,177.8,Rot::R0,"TS-1187A-B-A-B");stub(s,sw.pin("1"),net,-7.62);rail(s,sw.pin("2"),"GND");}
 let pd=resistor(s,"R15","100k / 1%","0402WGF1003TCE",205.74,106.68);stub(s,pd.pin("1"),"USB_500",7.62);rail(s,pd.pin("2"),"GND");
 for(i,n)in["CC1_ADC","CC2_ADC","VBAT_ADC","USB_DN","USB_DP","PGOOD_N"].iter().enumerate(){hp(s,n,25.4,218.44+i as f64*7.62,false);}
 for(i,n)in["BCLK","LRCLK","DIN","AMP_EN","USB_500"].iter().enumerate(){hp(s,n,134.62,218.44+i as f64*7.62,true);}
 for(rf,n,x,y)in[("TP10","MCU_EN",203.2,50.8),("TP11","BOOT",238.76,50.8),("TP12","UART_TX",203.2,73.66),("TP13","PGOOD_N",238.76,73.66),("TP14","GND",274.32,73.66)]{test(s,rf,n,x,y);}
 note(s,25.4,276.86,"Hold BOOT, tap RESET to recover USB download mode. GPIO2/8/9 pull high at reset.\nUSB_500 stays low until a supported USB source is confirmed; reset restores the low input limit.");
}
fn audio(s:&mut Builder){
 note(s,25.4,20.32,"48 kHz standard I2S; 8-ohm dynamic speaker");
 for(i,n)in["BCLK","LRCLK","DIN","AMP_EN"].iter().enumerate(){hp(s,n,25.4,45.72+i as f64*7.62,false);}
 let u=s.place_with(Place::part("AMP","U4","MAX98357AETE+T","CalSource:MAX98357A_T1633",152.4,101.6).field("MPN","MAX98357AETE+T").datasheet("https://www.analog.com/media/en/technical-documentation/data-sheets/max98357a-max98357b.pdf").ref_at(43.18,-40.64).value_at(43.18,-35.56));
 for(n,net)in[("16","BCLK"),("14","LRCLK"),("1","DIN")]{stub(s,u.pin(n),net,-10.16);}
 for n in["7","8"]{rail_len(s,u.pin(n),"VSYS",if n=="7"{7.62}else{12.7});}
 for(n,l)in[("3",5.08),("11",10.16),("15",15.24),("17",20.32)]{s.power_on_pin_len("GND",u.pin(n),l);}
 for n in["5","6","12","13"]{s.no_connect(u.pin(n));}
 let en=part(s,"Device:R","R21","1k / 1%",R,96.52,116.84,Rot::R90,"0402WGF1001TCE");stub(s,en.pin("1"),"GATE_OUT",-10.16);s.wire(en.pin("2"),u.pin("4"));s.label(at(114.3,116.84),"AMP_SD");
 let pd=resistor(s,"R22","100k / 1%","0402WGF1003TCE",71.12,142.24);stub(s,pd.pin("1"),"AMP_EN",-10.16);rail(s,pd.pin("2"),"GND");
 let gate=s.place_with(Place::part("AMP_GATE","U7","SN74LVC1G97DBVR","Package_TO_SOT_SMD:SOT-23-6",284.48,177.8).field("MPN","SN74LVC1G97DBVR").field("LCSC","C128411").datasheet("https://www.ti.com/lit/ds/symlink/sn74lvc1g97.pdf").ref_at(-35.56,-20.32).value_at(-35.56,-15.24));
 stub(s,gate.pin("3"),"AMP_EN",-12.7);stub(s,gate.pin("6"),"BUCK_EN",-12.7);stub(s,gate.pin("4"),"GATE_OUT",25.4);rail(s,gate.pin("5"),"+3V3");for n in["1","2"]{rail(s,gate.pin(n),"GND");}
 let sd=resistor(s,"R24","2k2 / 1%","0402WGF2201TCE",111.76,142.24);s.wires(&[at(111.76,116.84),sd.pin("1")]);s.tee(at(111.76,116.84));rail(s,sd.pin("2"),"GND");
 cap(s,"C23","100n / 16V","CL05B104KO5NNNC",C,76.2,231.14,"+3V3");cap(s,"C8","22u / 25V","CL21A226MAQNNNE","Capacitor_SMD:C_0805_2012Metric",45.72,231.14,"VSYS");hp(s,"BUCK_EN",25.4,83.82,false);
 let g=resistor(s,"R23","100k / 1%","0402WGF1003TCE",205.74,154.94);s.wires(&[u.pin("2"),at(205.74,121.92),g.pin("1")]);rail(s,g.pin("2"),"VSYS");
 let sp=s.place_with(Place::real("Device:Speaker","LS1","AS01508MR-6-R","CalSource:AS01508MR_CaseMounted_2Wire",259.08,101.6).field("MPN","AS01508MR-6-R").field("Assembly","Hand-fit speaker, two short wires").fields_beside(Side::Right));
 for(n,sn,net,x)in[("9","1","SPK_P",233.68),("10","2","SPK_N",228.6)]{let(_,sy)=xy(sp.pin(sn));let(_,uy)=xy(u.pin(n));s.wires(&[u.pin(n),at(x,uy),at(x,sy),sp.pin(sn)]);s.label(at(198.12,uy),net);}
 cap(s,"C21","22u / 25V","CL21A226MAQNNNE","Capacitor_SMD:C_0805_2012Metric",45.72,198.12,"VSYS");cap(s,"C22","100n / 16V","CL05B104KO5NNNC",C,76.2,198.12,"VSYS");
 for(rf,n,x)in[("TP20","BCLK",119.38),("TP21","LRCLK",152.4),("TP22","DIN",185.42),("TP23","AMP_SD",218.44),("TP24","GND",251.46)]{test(s,rf,n,x,198.12);}
 for(rf,n,x)in[("TP25","SPK_P",119.38),("TP26","SPK_N",152.4),("TP27","VSYS",185.42),("TP28","GND",218.44)]{test(s,rf,n,x,231.14);}
 note(s,25.4,264.16,"Gain = 3 dB (100k to VSYS); SD high selects LEFT. R21/R24 bound SD high and shutdown levels.\nEnable only after valid clocks and fresh samples; mute on underrun or disconnect.\nSpeaker outputs switch. Probe differentially; neither terminal is ground.");
}
fn power(s:&mut Builder){
 note(s,25.4,20.32,"Protected 1S pouch cell; charge remains available with system switched off");
 let j=part(s,"Connector_Generic:Conn_01x02","J2","Battery socket / JST-PH","Connector_JST:JST_PH_S2B-PH-SM4-TB_1x02-1MP_P2.00mm_Horizontal",66.04,55.88,Rot::R0,"S2B-PH-SM4-TB(LF)(SN)");rail(s,j.pin("1"),"+BATT");rail(s,j.pin("2"),"GND");
 let bt=s.place_with(Place::real("Device:Battery_Cell","BT1","FLY.502728.390 / 390mAh","",25.4,60.96).no_board(true).field("MPN","FLY.502728.390").field("LCSC","C5154896").field("Manufacturer","FLYOUNG").field("Assembly","Post-reflow protected wired pack; fit genuine PHR-2 and two qualified PH contacts on bare stranded leads").field("Termination","Remove tinned tips before crimp; verify wire OD and terminal match; red to J2-1 positive, black to J2-2 ground").datasheet("${KIPRJMOD}/../battery/FLY-502728-390-C5154896.pdf").ref_at(0.,-10.16).value_at(0.,7.62));
 if let Some(kicad_sch::SchItem::Symbol(x))=s.file.items.last_mut(){x.symbol.excluded_from_pos_files=true;}
 s.wire(bt.pin("1"),at(53.34,55.88));s.wires(&[bt.pin("2"),at(45.72,63.5),at(45.72,58.42),at(53.34,58.42)]);
 note(s,25.4,91.44,"Fit PHR-2 to pack leads after reflow.\nRed -> J2 pin 1 (+); black -> pin 2 (GND).");
 let u=s.place_with(Place::part("CHARGER","U2","BQ24072TRGTR","CalSource:VQFN-16_TI_RGT",121.92,83.82).field("MPN","BQ24072TRGTR").datasheet("https://www.ti.com/lit/ds/symlink/bq24072t.pdf").ref_at(-40.64,-48.26).value_at(-40.64,-43.18));
 rail(s,u.pin("13"),"VBUS");rail(s,u.pin("2"),"+BATT");rail(s,u.pin("10"),"VSYS");rail(s,u.pin("8"),"GND");s.power_on_pin_len("GND",u.pin("17"),7.62);
 stub(s,u.pin("6"),"USB_500",-12.7);for n in["5","4","15"]{rail(s,u.pin(n),"GND");}s.no_connect(u.pin("14"));
 for(rf,n,val,mpn,x)in[("R1","16","2k94 / 1%","0603WAF2941T5E",86.36),("R2","12","2k2 / 1%","0402WGF2201TCE",116.84)]{let r=resistor(s,rf,val,mpn,x,154.94);let(px,_py)=xy(u.pin(n));s.wires(&[u.pin(n),at(px,139.7),at(x,139.7),r.pin("1")]);rail(s,r.pin("2"),"GND");}
 stub(s,u.pin("1"),"TS",12.7);stub(s,u.pin("7"),"PGOOD_N",12.7);stub(s,u.pin("9"),"CHG_N",12.7);
 let pg=resistor(s,"R3","10k / 1%","0402WGF1002TCE",175.26,55.88);rail(s,pg.pin("1"),"+3V3");stub(s,pg.pin("2"),"PGOOD_N",10.16);
 // Divider biases TS from IN; NTC is physically bonded to cell, not the PCB.
 let t=resistor(s,"R4","49k9 / 1%","0402WGF4992TCE",226.06,55.88);rail(s,t.pin("1"),"VBUS");
 let bot=resistor(s,"R5","100k / 1%","0402WGF1003TCE",226.06,106.68);rail(s,bot.pin("2"),"GND");s.wire(t.pin("2"),bot.pin("1"));s.label(at(226.06,81.28),"NTC_NODE");s.tee(at(226.06,81.28));
 let sr=part(s,"Device:R","R6","100k / 1%",R,269.24,81.28,Rot::R90,"0402WGF1003TCE");s.wire(at(226.06,81.28),sr.pin("1"));stub(s,sr.pin("2"),"TS",10.16);
 let ntc=part(s,"Connector_Generic:Conn_01x02","J3","CELL NTC / 103JT-025","CalSource:NTC_2Wire_Pads",274.32,116.84,Rot::R0,"103JT-025");stub(s,ntc.pin("1"),"NTC_NODE",-12.7);rail(s,ntc.pin("2"),"GND");
 cap(s,"C1","4u7 / 16V","CL05A475MO5NUNC",C,35.56,111.76,"VBUS");cap(s,"C7","1u / 25V","CL05A105KA5NQNC",C,66.04,111.76,"VBUS");cap(s,"C2","22u / 25V","CL21A226MAQNNNE","Capacitor_SMD:C_0805_2012Metric",35.56,154.94,"+BATT");cap(s,"C3","22u / 25V","CL21A226MAQNNNE","Capacitor_SMD:C_0805_2012Metric",177.8,154.94,"VSYS");
 let led=part(s,"Device:LED","D2","CHARGING / green","LED_SMD:LED_0603_1608Metric",279.4,154.94,Rot::R0,"CTL0603FGR3T");stub(s,led.pin("1"),"CHG_N",-7.62);let lr=resistor(s,"R7","1k / 1%","0402WGF1001TCE",248.92,154.94);rail(s,lr.pin("1"),"VSYS");let(lx,ly)=xy(led.pin("2"));let(rx,ry)=xy(lr.pin("2"));s.wires(&[lr.pin("2"),at(rx,ry+7.62),at(lx,ry+7.62),at(lx,ly),led.pin("2")]);
 hp(s,"USB_500",25.4,233.68,false);hp(s,"PGOOD_N",137.16,233.68,true);
 for(rf,n,x,y)in[("TP1","VBUS",325.12,50.8),("TP2","+BATT",325.12,76.2),("TP3","VSYS",325.12,101.6),("TP5","GND",360.68,76.2),("TP6","NTC_NODE",325.12,177.8),("TP7","CHG_N",325.12,203.2),("TP9","GND",360.68,203.2)]{test(s,rf,n,x,y);}
 flag(s,"#FLG02","GND",360.68,238.76);
 note(s,25.4,259.08,"J2 pin1 = protected pack positive; pin2 = ground. Check the actual mating plug before insertion.\nNTC must contact the pouch: Semitec 103JT-025, 10k, B25/85 = 3435 K. Open or short sensor inhibits charge.\nISET=2.94k: about 303 mA; USB input starts at 100 mA. TD grounded; TMR open retains safety timers.");
}

fn regulator(s:&mut Builder){
 note(s,25.4,20.32,"3.3V supply; switch and battery undervoltage cutoff");
 // The G33 threshold is 3.08V nominal; K33 is a different threshold.
 let uv=s.place_with(Place::part("UVLO","U6","TPS3839G33DBZR","Package_TO_SOT_SMD:SOT-23",45.72,76.20).field("MPN","TPS3839G33DBZR").datasheet("https://www.ti.com/lit/ds/symlink/tps3839.pdf").ref_at(-20.32,-15.24).value_at(-20.32,-10.16));rail(s,uv.pin("3"),"VSYS");rail(s,uv.pin("1"),"GND");cap(s,"C9","100n / 16V","CL05B104KO5NNNC",C,25.4,116.84,"VSYS");
 let iso=part(s,"Device:R","R8","10k / 1%",R,88.9,76.20,Rot::R90,"0402WGF1002TCE");s.wire(uv.pin("2"),iso.pin("1"));s.label(at(73.66,76.2),"UV_OK");
 let sw=part(s,"Switch:SW_SPDT","S1","POWER","CalSource:MK-12C02-G025",124.46,76.20,Rot::R180,"MK-12C02-G025");let(_,wy)=xy(sw.pin("1"));s.wires(&[iso.pin("2"),at(106.68,76.2),at(106.68,wy),sw.pin("1")]);rail(s,sw.pin("3"),"GND");stub(s,sw.pin("2"),"BUCK_EN",10.16);
 let pd=resistor(s,"R9","100k / 1%","0402WGF1003TCE",101.6,116.84);stub(s,pd.pin("1"),"BUCK_EN",-7.62);rail(s,pd.pin("2"),"GND");
 let bb=s.place_with(Place::part("BUCKBOOST","U3","TPS631000DRLR","CalSource:SOT-583_TI_DRL",208.28,93.98).field("MPN","TPS631000DRLR").datasheet("https://www.ti.com/lit/ds/symlink/tps631000.pdf").ref_at(0.,-45.72).value_at(0.,-40.64));rail(s,bb.pin("4"),"VSYS");stub(s,bb.pin("5"),"BUCK_EN",-10.16);rail(s,bb.pin("6"),"VSYS");rail(s,bb.pin("7"),"GND");rail(s,bb.pin("1"),"+3V3");
 let l=part(s,"Device:L","L1","1u / Isat4.3A","CalSource:DFE252012P",208.28,58.42,Rot::R90,"DFE252012P-1R0M=P2");for(n,pin)in[("3","1"),("2","2")]{let(x,_)=xy(bb.pin(n));s.wires(&[bb.pin(n),at(x,58.42),l.pin(pin)]);}
 let ft=resistor(s,"R10","560k / 1%","0603WAF5603T5E",269.24,78.74);let fb=resistor(s,"R16","100k / 1%","0402WGF1003TCE",269.24,127.00);rail(s,ft.pin("1"),"+3V3");rail(s,fb.pin("2"),"GND");s.wire(ft.pin("2"),fb.pin("1"));s.wire(bb.pin("8"),at(269.24,104.14));s.tee(at(269.24,104.14));
 cap(s,"C4","22u / 25V","CL21A226MAQNNNE","Capacitor_SMD:C_0805_2012Metric",35.56,182.88,"VSYS");cap(s,"C5","22u / 25V","CL21A226MAQNNNE","Capacitor_SMD:C_0805_2012Metric",71.12,182.88,"+3V3");cap(s,"C6","22u / 25V","CL21A226MAQNNNE","Capacitor_SMD:C_0805_2012Metric",106.68,182.88,"+3V3");
 let top=resistor(s,"R17","1M / 1%","0402WGF1004TCE",170.18,170.18);let bottom=resistor(s,"R18","100k / 1%","0402WGF1003TCE",170.18,213.36);rail(s,top.pin("1"),"+BATT");let low=resistor(s,"R19","100k / 1%","0402WGF1003TCE",170.18,231.14);s.wire(bottom.pin("2"),low.pin("1"));rail(s,low.pin("2"),"GND");s.wire(top.pin("2"),bottom.pin("1"));s.wire(at(170.18,190.50),at(208.28,190.50));s.label(at(208.28,190.50),"VBAT_ADC");s.tee(at(170.18,190.50));let c=part(s,"Device:C","C10","100n / 16V",C,208.28,213.36,Rot::R0,"CL05B104KO5NNNC");s.wire(at(208.28,190.50),c.pin("1"));rail(s,c.pin("2"),"GND");
 hp(s,"VBAT_ADC",25.4,254.,true);hp(s,"BUCK_EN",137.16,254.,true);
 for(rf,n,x,y)in[("TP4","+3V3",325.12,76.2),("TP8","BUCK_EN",325.12,127.),("TP16","VBAT_ADC",325.12,177.8),("TP17","GND",360.68,127.)]{test(s,rf,n,x,y);}
 note(s,25.4,266.7,"S1 switches 3.3 V; charging stays active. UVLO is a backup near 3.08 V SYS.\nFirmware stops at 3.65 V indicated battery; qualify ADC error and transient response.\nC5+C6: at least 10.4 uF effective over bias/temperature. Keep VOUT/GND connections short.");
}

fn usb(s:&mut Builder){
 note(s,25.4,20.32,"USB-C sink: charge and native USB serial / JTAG");
 let j=s.place_with(Place::part("USBC","J1","TYPE-C-31-M-12","CalSource:USB_C_Receptacle_HRO_TYPE-C-31-M-12",55.88,76.2).field("MPN","TYPE-C-31-M-12").field("LCSC","C165948").datasheet("https://www.lcsc.com/datasheet/C165948.pdf").ref_at(-25.4,-43.18).value_at(-25.4,-38.1));
 rail(s,j.pin("A4"),"VBUS");rail(s,j.pin("A1"),"GND");s.no_connect(j.pin("A8"));s.no_connect(j.pin("B8"));
 for(n,name)in[("A5","CC1"),("B5","CC2"),("A6","USB_DP_CONN"),("A7","USB_DN_CONN")]{stub(s,j.pin(n),name,12.7);}
 let es=s.place_with(Place::part("ESD4","D1","SRV05-4.TCT","Package_TO_SOT_SMD:SOT-23-6",162.56,73.66).field("MPN","SRV05-4.TCT").field("LCSC","C13612").datasheet("https://www.semtech.com/uploads/documents/srv05-4.pdf").ref_at(30.48,-30.48).value_at(30.48,-25.4));
 rail(s,es.pin("5"),"VBUS");rail(s,es.pin("2"),"GND");for(n,name,dx)in[("1","USB_DP_CONN",-12.7),("3","USB_DN_CONN",-12.7),("4","CC1",12.7),("6","CC2",12.7)]{stub(s,es.pin(n),name,dx);}
 for(rf,name,net,y)in[("R37","USB_DP_CONN","USB_DP",127.),("R38","USB_DN_CONN","USB_DN",147.32)]{let r=part(s,"Device:R",rf,"22R / 5%",R,162.56,y,Rot::R90,"0402WGF220JTCE");stub(s,r.pin("1"),name,-12.7);stub(s,r.pin("2"),net,12.7);}
 for(a,b,c,d,e,n,adc,x)in[("R31","R33","R35","C31","R39","CC1","CC1_ADC",50.8),("R32","R34","R36","C32","R40","CC2","CC2_ADC",228.6)]{
  let rd=resistor(s,a,"5k1 / 1%","0402WGF5101TCE",x,190.5);stub(s,rd.pin("1"),n,-10.16);rail(s,rd.pin("2"),"GND");
  let rt=resistor(s,b,"1M / 1%","0402WGF1004TCE",x+40.64,170.18);stub(s,rt.pin("1"),n,-10.16);
  let rb=resistor(s,c,"100k / 1%","0402WGF1003TCE",x+40.64,220.98);let low=resistor(s,e,"100k / 1%","0402WGF1003TCE",x+40.64,241.3);s.wire(rb.pin("2"),low.pin("1"));rail(s,low.pin("2"),"GND");s.wire(rt.pin("2"),rb.pin("1"));s.wire(at(x+40.64,195.58),at(x+78.74,195.58));s.label(at(x+78.74,195.58),adc);s.tee(at(x+40.64,195.58));
  let fc=part(s,"Device:C",d,"4n7 / 100V","Capacitor_SMD:C_0603_1608Metric",x+78.74,220.98,Rot::R0,"CC0603KRX7R0BB472");s.wire(at(x+78.74,195.58),fc.pin("1"));rail(s,fc.pin("2"),"GND");
 }
 for(i,n)in["CC1_ADC","CC2_ADC","USB_DN","USB_DP"].iter().enumerate(){hp(s,n,25.4+i as f64*83.82,256.54,true);}
 for(rf,n,x)in[("TP30","USB_DP",246.38),("TP31","USB_DN",279.4),("TP32","GND",312.42)]{test(s,rf,n,x,116.84);}
 flag(s,"#FLG03","VBUS",350.52,53.34);
 note(s,25.4,276.86,"Each CC has a 5.1k Rd; both ADC lower legs are 100k + 100k. Use calibrated 0 dB readings.
Start at USB100; USB500 requires stable supported Rp or explicit USB permission.
D1 protects data, CC and VBUS. Keep its ground return short.");
}

fn main(){
 let out=PathBuf::from(std::env::args().nth(1).unwrap_or_else(||"hardware".into()));
 let mut b=Builder::new("Rechargeable live acoustic calibration source — A4");defs(&mut b);b.load_fp_lib("CalSource",out.join("CalSource.pretty").to_str().unwrap());
 let us=b.sheet("USB-C input and data","usb",SheetRect::new(25.4,50.8,55.88,66.04));
 let p=b.sheet("Charge and system power","power",SheetRect::new(25.4,154.94,55.88,50.8));
 let v=b.sheet("3.3V and undervoltage cutoff","regulator",SheetRect::new(116.84,180.34,60.96,43.18));
 let r=b.sheet("Wi-Fi / BLE controller","radio",SheetRect::new(116.84,50.8,60.96,101.6));
 let a=b.sheet("Speaker output","audio",SheetRect::new(218.44,50.8,60.96,66.04));
 for sh in [us,p,v,r,a]{b.sheet_field_pos(sh,kicad_sch::FieldT::SheetName,0.,-7.62);b.sheet_field_pos(sh,kicad_sch::FieldT::SheetFilename,0.,-2.54);}
 radio(b.sheet_body(r));audio(b.sheet_body(a));
 // Separate sheets keep each power loop and interface readable.
 power(b.sheet_body(p));regulator(b.sheet_body(v));
 usb(b.sheet_body(us));
 for(i,name)in["CC1_ADC","CC2_ADC","USB_DN","USB_DP"].iter().enumerate(){let q=b.sheet_pin_shaped(us,name,SheetSide::Right,12.7+i as f64*12.7,LabelFlagShape::Output);let z=b.sheet_pin_shaped(r,name,SheetSide::Left,12.7+i as f64*12.7,LabelFlagShape::Input);b.wire(q,z);}
 for(i,name)in["BCLK","LRCLK","DIN","AMP_EN"].iter().enumerate(){let q=b.sheet_pin_shaped(r,name,SheetSide::Right,12.7+i as f64*12.7,LabelFlagShape::Output);let z=b.sheet_pin_shaped(a,name,SheetSide::Left,12.7+i as f64*12.7,LabelFlagShape::Input);b.wire(q,z);}
 let adc=b.sheet_pin_shaped(v,"VBAT_ADC",SheetSide::Left,15.24,LabelFlagShape::Output);let z=b.sheet_pin_shaped(r,"VBAT_ADC",SheetSide::Left,68.58,LabelFlagShape::Input);b.wires(&[adc,at(99.06,195.58),at(99.06,119.38),z]);
 let cur=b.sheet_pin_shaped(r,"USB_500",SheetSide::Left,78.74,LabelFlagShape::Output);let z=b.sheet_pin_shaped(p,"USB_500",SheetSide::Right,33.02,LabelFlagShape::Input);b.wires(&[cur,at(104.14,129.54),at(104.14,187.96),z]);
 let be=b.sheet_pin_shaped(v,"BUCK_EN",SheetSide::Right,15.24,LabelFlagShape::Output);let ae=b.sheet_pin_shaped(a,"BUCK_EN",SheetSide::Left,58.42,LabelFlagShape::Input);b.wires(&[be,at(195.58,195.58),at(195.58,109.22),ae]);
 let pg=b.sheet_pin_shaped(p,"PGOOD_N",SheetSide::Right,43.18,LabelFlagShape::Output);let z=b.sheet_pin_shaped(r,"PGOOD_N",SheetSide::Left,91.44,LabelFlagShape::Input);b.wires(&[pg,at(109.22,198.12),at(109.22,142.24),z]);
 note(&mut b,25.4,27.94,"A4 — rechargeable live acoustic calibration source");
 note(&mut b,25.4,241.3,"USB-C charging; protected 1S pouch cell.\nCustom Wi-Fi or BLE host streams arbitrary sound.\n48 kHz I2S output; front-facing speaker in sealed case.\nSMT assembly on one face; battery and speaker hand-fitted.");
 b.file.title_block.date="2026-11-06".into();b.file.title_block.revision="A4".into();for sh in [us,p,v,r,a]{let s=b.sheet_body(sh);s.file.title_block.date="2026-11-06".into();s.file.title_block.revision="A4".into();}
 b.save(&out,"cal-source-a4").expect("save");
 let finish=std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("finish_schematic.py");assert!(std::process::Command::new("python3").arg(finish).arg(&out).status().expect("schematic finish").success());
}
