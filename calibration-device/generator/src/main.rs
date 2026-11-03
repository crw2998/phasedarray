use std::path::PathBuf;
use trailcam_gen::builder::*;
use kicad_sch::ElectricalPinType as E;
const R:&str="Resistor_SMD:R_0603_1608Metric";
const C:&str="Capacitor_SMD:C_0603_1608Metric";
fn xy(p:Vector2I)->(f64,f64){(p.x as f64/10000.,p.y as f64/10000.)}
fn stub(b:&mut Builder,p:Vector2I,name:&str,dx:f64){let(x,y)=xy(p);let q=at(x+dx,y);b.wire(p,q);b.label(q,name);}
fn rail(b:&mut Builder,p:Vector2I,name:&str){b.power_on_pin(name,p);}
fn passive(b:&mut Builder,lib:&str,rf:&str,val:&str,fp:&str,x:f64,y:f64,rot:Rot,mpn:&str)->Sym {
 b.place_with(Place::real(lib,rf,val,fp,x,y).rot(rot).field("MPN",mpn).fields_beside(Side::Right))
}
fn cap(b:&mut Builder,rf:&str,val:&str,mpn:&str,x:f64,y:f64)->Sym{
 let s=passive(b,"Device:C",rf,val,C,x,y,Rot::R0,mpn); rail(b,s.pin("1"),"VDD");rail(b,s.pin("2"),"GND");s
}
fn test(b:&mut Builder,rf:&str,name:&str,x:f64,y:f64)->Sym{
 b.place_with(Place::real("Connector:TestPoint",rf,name,"TestPoint:TestPoint_Pad_D1.0mm",x,y).no_bom(true))
}
fn note(b:&mut Builder,x:f64,y:f64,text:&str){
 b.text(at(x,y),text); if let Some(kicad_sch::SchItem::Text(t))=b.file.items.last_mut(){t.text.attrs.halign=kicad_eda::GrTextHAlign::Left;}
}
fn defs(b:&mut Builder){
 b.with_lib_name("CalSource");
 for l in ["Device","power","Connector","Switch","RF_Module","Analog_DAC","Transistor_FET"]{b.load_lib(l,&format!("/usr/share/kicad/symbols/{l}.kicad_sym"));}
 b.define("DAC7311","DAC7311IDCKR","U",&[
 Pin::new("1","~{SYNC}",-15.24,-5.08,Side::Left,E::Input),Pin::new("2","SCLK",-15.24,0.,Side::Left,E::Input),Pin::new("3","DIN",-15.24,5.08,Side::Left,E::Input),
 Pin::new("4","AVDD/VREF",0.,-15.24,Side::Top,E::PowerIn),Pin::new("5","GND",0.,15.24,Side::Bottom,E::PowerIn),Pin::new("6","VOUT",15.24,0.,Side::Right,E::Output)],vec![rect_filled(-12.7,-12.7,12.7,12.7)]);
 b.define("TLV9002S","TLV9002SIDGSR","U",&[
 Pin::new("1","OUT1",12.7,-20.32,Side::Right,E::Output),Pin::new("2","IN1-",-12.7,-15.24,Side::Left,E::Input),Pin::new("3","IN1+",-12.7,-25.4,Side::Left,E::Input),
 Pin::new("4","GND",0.,38.1,Side::Bottom,E::PowerIn).with_len(12.7),Pin::new("5","SHDN1",-5.08,-5.08,Side::Bottom,E::Input).with_len(7.62),Pin::new("6","SHDN2",-5.08,35.56,Side::Bottom,E::Input).with_len(7.62),
 Pin::new("7","IN2+",-12.7,15.24,Side::Left,E::Input),Pin::new("8","IN2-",-12.7,25.4,Side::Left,E::Input),Pin::new("9","OUT2",12.7,20.32,Side::Right,E::Output),Pin::new("10","VDD",0.,-38.1,Side::Top,E::PowerIn).with_len(12.7)],
 vec![seg(-10.16,-30.48,-10.16,-10.16),seg(-10.16,-10.16,10.16,-20.32),seg(10.16,-20.32,-10.16,-30.48),seg(-10.16,10.16,-10.16,30.48),seg(-10.16,30.48,10.16,20.32),seg(10.16,20.32,-10.16,10.16)]);
 b.define("INVERTER","SN74AUP1G04DCKR","U",&[
 Pin::new("1","NC",0.,10.16,Side::Bottom,E::Passive),Pin::new("2","A",-10.16,0.,Side::Left,E::Input),Pin::new("3","GND",5.08,10.16,Side::Bottom,E::PowerIn),Pin::new("4","Y",10.16,0.,Side::Right,E::Output),Pin::new("5","VDD",0.,-10.16,Side::Top,E::PowerIn)],vec![rect_filled(-7.62,-7.62,7.62,7.62)]);
 b.define("AND","SN74AUP1G08DCKR","U",&[
 Pin::new("1","A",-10.16,-2.54,Side::Left,E::Input),Pin::new("2","B",-10.16,2.54,Side::Left,E::Input),Pin::new("3","GND",0.,10.16,Side::Bottom,E::PowerIn),Pin::new("4","Y",10.16,0.,Side::Right,E::Output),Pin::new("5","VDD",0.,-10.16,Side::Top,E::PowerIn)],vec![rect_filled(-7.62,-7.62,7.62,7.62)]);
 b.define("SUPERVISOR","TPS3839G25DBZR","U",&[
 Pin::new("1","GND",0.,10.16,Side::Bottom,E::PowerIn),Pin::new("2","POWER_OK",12.7,0.,Side::Right,E::Output),Pin::new("3","VDD",0.,-10.16,Side::Top,E::PowerIn)],vec![rect_filled(-10.16,-7.62,10.16,7.62)]);
}
fn main(){
 let out=PathBuf::from(std::env::args().nth(1).unwrap_or_else(||"hardware".into()));
 let mut b=Builder::new("Wireless acoustic calibration source — A1");defs(&mut b);
 let p=b.sheet("Cell supply","power",SheetRect::new(25.4,50.8,50.8,50.8));
 let r=b.sheet("BLE controller","radio",SheetRect::new(101.6,50.8,63.5,76.2));
 let a=b.sheet("Waveform output","audio",SheetRect::new(203.2,50.8,63.5,76.2));
 {
 let s=b.sheet_body(p);
 note(s,25.4,20.32,"CR2032 supply; replaceable primary cell");
 let bt=passive(s,"Device:Battery_Cell","BT1","CR2032 / BC-2003","Battery:BatteryHolder_MPD_BC2003_1x2032",40.64,60.96,Rot::R0,"BC-2003");
 rail(s,bt.pin("2"),"GND");
 // Mechanical switch is before reverse-polarity FET: no powered input connector.
 let sw=s.place_with(Place::real("Switch:SW_SPDT","S1","PCM12SMTR","Button_Switch_SMD:SW_SPDT_PCM12",71.12,50.8).field("MPN","PCM12SMTR"));
 s.wires(&[bt.pin("1"),at(40.64,50.8),sw.pin("2")]);s.no_connect(sw.pin("3"));
 let q=s.place_with(Place::real("Transistor_FET:Q_PMOS_GSD","Q1","DMP1045U-7","Package_TO_SOT_SMD:SOT-23",101.6,50.8).rot(Rot::R90).field("MPN","DMP1045U-7").ref_at(0.,-17.78).value_at(0.,-13.97).datasheet("https://www.diodes.com/assets/Datasheets/DMP1045U.pdf"));
 // Standard GSD: gate1, source2, drain3. Source faces protected VDD.
 s.wires(&[sw.pin("1"),at(83.82,53.34),at(83.82,43.18),at(99.06,43.18),q.pin("3")]);rail(s,q.pin("1"),"GND");rail(s,q.pin("2"),"VDD");
 let (x,y)=xy(q.pin("2"));s.place_real("power:PWR_FLAG","#FLG01","PWR_FLAG","",x,y);let (x,y)=xy(bt.pin("2"));s.place_real("power:PWR_FLAG","#FLG02","PWR_FLAG","",x,y);
 for (rf,x) in [("C1",139.7),("C2",160.02)]{
 let c=s.place_with(Place::real("Device:C",rf,"100u / 6.3V","Capacitor_SMD:C_1210_3225Metric",x,60.96).field("MPN","GRM32ER60J107ME20L").fields_beside(Side::Right));rail(s,c.pin("1"),"VDD");rail(s,c.pin("2"),"GND");}
 cap(s,"C3","100n / 16V","GRM188R71C104KA01D",129.54,109.22);
 let u=s.place_with(Place::part("SUPERVISOR","U2","TPS3839G25DBZR","Package_TO_SOT_SMD:SOT-23",73.66,104.14).field("MPN","TPS3839G25DBZR").datasheet("https://www.ti.com/lit/ds/symlink/tps3839.pdf"));rail(s,u.pin("3"),"VDD");rail(s,u.pin("1"),"GND");
 s.wire(u.pin("2"),at(101.6,104.14));s.hier_label(at(101.6,104.14),"POWER_OK",LabelFlagShape::Output);
 for (rf,name,x) in [("TP1","VDD",180.34),("TP2","GND",205.74)]{let t=test(s,rf,name,x,109.22);rail(s,t.pin("1"),name);}
 for it in &mut s.file.items {if let kicad_sch::SchItem::Symbol(x)=it {if x.field(kicad_sch::FieldT::Reference).map(|f|f.text.text.starts_with("#FLG")).unwrap_or(false){if let Some(f)=x.field_mut(kicad_sch::FieldT::Value){f.text.visible=false;}}}}
 note(s,25.4,147.32,"POWER_OK falls at 2.325 V nominal and gates both amplifiers.\nProgrammer VREF is sense-only. Never connect an external supply with a cell installed.\nFit the battery after assembly. Do not reflow, charge or short the CR2032.");
 }
 {
 let s=b.sheet_body(r);
 note(s,25.4,20.32,"BLE custom audio service; 31,250 samples/s hardware clock");
 let u=s.place_with(Place::real("RF_Module:MDBT42Q-512K","U1","MDBT42Q-512KV2","RF_Module:Raytac_MDBT42Q",101.6,91.44).field("MPN","MDBT42Q-512KV2").ref_at(0.,-57.15).value_at(0.,-62.23).datasheet("https://www.raytac.com/upload/download_files/38a8a4a0aff945d8484507d60058109b.pdf"));
 let used=["1","2","9","10","11","12","13","14","24","25","26","27","28","35","36","37","39"];
 for(n,_)in u.pin_list(){if !used.contains(&n.as_str()){s.no_connect(u.pin(&n));}}
 for n in ["1","12","24","39"] {rail(s,u.pin(n),"GND");}s.power_on_pin_len("VDD",u.pin("11"),7.62);
 stub(s,u.pin("2"),"POWER_OK",20.32);
 let pg=at(205.74,83.82);s.hier_label(pg,"POWER_OK",LabelFlagShape::Input);stub(s,pg,"POWER_OK",12.7);let pgtest=test(s,"TP10","POWER_OK",233.68,111.76);stub(s,pgtest.pin("1"),"POWER_OK",7.62);
 for(n,name)in[("25","LRCK"),("26","SCK"),("27","SDOUT"),("28","AUDIO_EN"),("35","RESET"),("36","SWDCLK"),("37","SWDIO")]{stub(s,u.pin(n),name,if xy(u.pin(n)).0<101.6{-10.16}else{10.16});}
 let l1=passive(s,"Device:L","L1","10u / 0.2A","Inductor_SMD:L_0603_1608Metric",38.1,66.04,Rot::R0,"LQM18PN100MFRL");
 let l2=passive(s,"Device:L","L2","15n","Inductor_SMD:L_0402_1005Metric",38.1,86.36,Rot::R0,"LQG15HS15NJ02D");
 let(x,y)=xy(u.pin("10"));s.wire(u.pin("10"),at(x,y-7.62));s.label(at(x,y-7.62),"DCC");stub(s,l1.pin("1"),"DCC",-7.62);s.wire(l1.pin("2"),l2.pin("1"));
 stub(s,l2.pin("2"),"DEC4",-7.62);let(x,y)=xy(u.pin("9"));s.wire(u.pin("9"),at(x,y-12.7));s.label(at(x,y-12.7),"DEC4");
 let dec=passive(s,"Device:C","C4","1u / 16V",C,38.1,116.84,Rot::R0,"GRM188R71C105KA12D");stub(s,dec.pin("1"),"DEC4",-7.62);rail(s,dec.pin("2"),"GND");
 cap(s,"C5","10u / 6.3V","GRM188R60J106ME47D",66.04,139.7);cap(s,"C6","100n / 16V","GRM188R71C104KA01D",88.9,139.7);
 let xt=passive(s,"Device:Crystal","Y1","32.768k / CL6p","Crystal:Crystal_SMD_2012-2Pin_2.0x1.2mm",124.46,152.4,Rot::R0,"ABS06-32.768KHZ-6-T");
 for(n,name)in[("13","XL1"),("14","XL2")]{stub(s,u.pin(n),name,-15.24);}stub(s,xt.pin("1"),"XL1",-7.62);stub(s,xt.pin("2"),"XL2",7.62);
 for(rf,name,x)in[("C7","XL1",109.22),("C8","XL2",139.7)]{let c=passive(s,"Device:C",rf,"9p / C0G",C,x,172.72,Rot::R0,"GRM1885C1H9R0DA01D");stub(s,c.pin("1"),name,if x<120.{-7.62}else{7.62});rail(s,c.pin("2"),"GND");}
 for(rf,name,x)in[("TP3","SWDCLK",187.96),("TP4","SWDIO",210.82),("TP5","RESET",233.68)]{let t=test(s,rf,name,x,147.32);stub(s,t.pin("1"),name,7.62);}
 let pd=passive(s,"Device:R","R1","100k",R,203.2,111.76,Rot::R0,"RC0603FR-07100KL");stub(s,pd.pin("1"),"AUDIO_EN",7.62);rail(s,pd.pin("2"),"GND");
 for(i,name)in["LRCK","SCK","SDOUT","AUDIO_EN"].iter().enumerate(){let p=at(205.74,45.72+i as f64*7.62);s.hier_label(p,name,LabelFlagShape::Output);stub(s,p,name,12.7);}
 note(s,177.8,172.72,"SWD pads: target-powered only.\nVREF = TP1; GND = TP2.\nNo external flash required.\nReserve 128 KiB for cached audio.");
 }
 {
 let s=b.sheet_body(a);
 note(s,20.32,20.32,"12-bit waveform reconstruction and AC-coupled differential piezo drive");
 // Inputs have real wire stubs and consistent names. LRCK low carries RIGHT word in Aligned mode.
 for(i,name)in["LRCK","SCK","SDOUT","AUDIO_EN","POWER_OK"].iter().enumerate(){let p=at(20.32,40.64+i as f64*7.62);s.hier_label(p,name,LabelFlagShape::Input);stub(s,p,name,12.7);}
 let inv=s.place_with(Place::part("INVERTER","U3","SN74AUP1G04DCKR","Package_TO_SOT_SMD:SOT-353_SC-70-5",66.04,86.36).field("MPN","SN74AUP1G04DCKR").datasheet("https://www.ti.com/lit/ds/symlink/sn74aup1g04.pdf"));
 stub(s,inv.pin("2"),"SCK",-7.62);stub(s,inv.pin("4"),"DAC_SCLK",7.62);rail(s,inv.pin("5"),"VDD");rail(s,inv.pin("3"),"GND");s.no_connect(inv.pin("1"));
 let d=s.place_with(Place::part("DAC7311","U4","DAC7311IDCKR","Package_TO_SOT_SMD:SOT-363_SC-70-6",104.14,53.34).field("MPN","DAC7311IDCKR").datasheet("https://www.ti.com/lit/ds/symlink/dac7311.pdf"));
 for(n,name)in[("1","LRCK"),("2","DAC_SCLK"),("3","SDOUT")]{stub(s,d.pin(n),name,-7.62);}rail(s,d.pin("4"),"VDD");rail(s,d.pin("5"),"GND");
 // Two passive reconstruction poles. Two equal RCs load each other deliberately.
 let ra=passive(s,"Device:R","R2","3k3","Resistor_SMD:R_0402_1005Metric",139.7,53.34,Rot::R90,"RC0402FR-073K3L");let rb=passive(s,"Device:R","R3","3k3","Resistor_SMD:R_0402_1005Metric",167.64,53.34,Rot::R90,"RC0402FR-073K3L");
 let ca=passive(s,"Device:C","C9","2n2 / C0G","Capacitor_SMD:C_0402_1005Metric",152.4,68.58,Rot::R0,"GRM1555C1H222JA01D");let cb=passive(s,"Device:C","C10","2n2 / C0G","Capacitor_SMD:C_0402_1005Metric",180.34,68.58,Rot::R0,"GRM1555C1H222JA01D");
 s.wire(d.pin("6"),ra.pin("1"));s.wires(&[ra.pin("2"),at(152.4,53.34),rb.pin("1")]);s.wire(at(152.4,53.34),ca.pin("1"));s.tee(at(152.4,53.34));
 s.wires(&[rb.pin("2"),at(180.34,53.34),at(195.58,53.34)]);s.wire(at(180.34,53.34),cb.pin("1"));s.tee(at(180.34,53.34));s.label(at(195.58,53.34),"AUDIO_LP");rail(s,ca.pin("2"),"GND");rail(s,cb.pin("2"),"GND");
 let amp=s.place_with(Place::part("TLV9002S","U5","TLV9002SIDGSR","Package_SO:VSSOP-10_3x3mm_P0.5mm",172.72,132.08).ref_at(0.,0.).value_at(0.,3.81).field("MPN","TLV9002SIDGSR").datasheet("https://www.ti.com/lit/ds/symlink/tlv9002.pdf"));
 rail(s,amp.pin("10"),"VDD");rail(s,amp.pin("4"),"GND");stub(s,amp.pin("3"),"AUDIO_LP",-10.16);stub(s,amp.pin("7"),"VMID",-10.16);
 // Channel A follower: feedback drawn as a local loop.
 s.wires(&[amp.pin("1"),at(190.5,111.76),at(190.5,96.52),at(147.32,96.52),at(147.32,116.84),amp.pin("2")]);s.label(at(190.5,111.76),"BUF_A");
 for n in["5","6"]{stub(s,amp.pin(n),"AMP_RUN",-10.16);}
 let rin=passive(s,"Device:R","R4","10k / 0.1%",R,132.08,157.48,Rot::R90,"RT0603BRD0710KL");
 s.wires(&[at(147.32,96.52),at(121.92,96.52),at(121.92,157.48),rin.pin("1")]);s.tee(at(147.32,96.52));
 s.wires(&[rin.pin("2"),at(147.32,157.48),amp.pin("8")]);s.tee(at(147.32,157.48));
 let rf=passive(s,"Device:R","R5","10k / 0.1%",R,172.72,180.34,Rot::R90,"RT0603BRD0710KL");
 s.wires(&[at(147.32,157.48),at(147.32,180.34),rf.pin("1")]);s.wires(&[amp.pin("9"),at(198.12,152.4),at(198.12,180.34),rf.pin("2")]);s.label(at(198.12,152.4),"BUF_B");
 let ra=passive(s,"Device:R","R6","100R",R,228.6,111.76,Rot::R90,"RC0603FR-07100RL");s.wires(&[amp.pin("1"),ra.pin("1")]);s.tee(at(190.5,111.76));
 let rb=passive(s,"Device:R","R7","100R",R,228.6,152.4,Rot::R90,"RC0603FR-07100RL");s.wire(amp.pin("9"),rb.pin("1"));s.tee(at(198.12,152.4));
 let ac=passive(s,"Device:C","C11","1u / 16V",C,254.,111.76,Rot::R90,"GRM188R71C105KA12D");s.wire(ra.pin("2"),ac.pin("1"));
 let bz=s.place_with(Place::real("Device:Buzzer","BZ1","PKLCS1212E4001-R1","Buzzer_Beeper:Buzzer_Murata_PKLCS1212E",281.94,132.08).field("MPN","PKLCS1212E4001-R1").fields_beside(Side::Right));
 let (_,yp)=xy(bz.pin("1"));let(_,yn)=xy(bz.pin("2"));
 s.wires(&[ac.pin("2"),at(261.62,111.76),at(274.32,111.76),at(274.32,yp),bz.pin("1")]);s.label(at(274.32,111.76),"PIEZO_A");
 s.wires(&[rb.pin("2"),at(261.62,152.4),at(274.32,152.4),at(274.32,yn),bz.pin("2")]);s.label(at(274.32,152.4),"PIEZO_B");
 let bleed=passive(s,"Device:R","R8","1M",R,261.62,132.08,Rot::R0,"RC0603FR-071ML");s.wire(at(261.62,111.76),bleed.pin("1"));s.tee(at(261.62,111.76));s.wire(bleed.pin("2"),at(261.62,152.4));s.tee(at(261.62,152.4));
 let top=passive(s,"Device:R","R9","100k / 0.1%",R,55.88,124.46,Rot::R0,"RT0603BRD07100KL");let bot=passive(s,"Device:R","R10","100k / 0.1%",R,55.88,147.32,Rot::R0,"RT0603BRD07100KL");rail(s,top.pin("1"),"VDD");s.wires(&[top.pin("2"),at(55.88,137.16),bot.pin("1")]);s.tee(at(55.88,137.16));s.wires(&[at(55.88,137.16),at(83.82,137.16)]);s.label(at(83.82,137.16),"VMID");rail(s,bot.pin("2"),"GND");
 let mid=passive(s,"Device:C","C12","1u / 16V",C,83.82,154.94,Rot::R0,"GRM188R71C105KA12D");s.wire(at(83.82,137.16),mid.pin("1"));rail(s,mid.pin("2"),"GND");
 let gate=s.place_with(Place::part("AND","U6","SN74AUP1G08DCKR","Package_TO_SOT_SMD:SOT-353_SC-70-5",71.12,187.96).field("MPN","SN74AUP1G08DCKR").datasheet("https://www.ti.com/lit/ds/symlink/sn74aup1g08.pdf"));rail(s,gate.pin("5"),"VDD");rail(s,gate.pin("3"),"GND");stub(s,gate.pin("1"),"AUDIO_EN",-7.62);stub(s,gate.pin("2"),"POWER_OK",-7.62);stub(s,gate.pin("4"),"AMP_RUN",7.62);
 for(rf,x,y)in[("C13",109.22,236.22),("C14",134.62,236.22),("C15",160.02,236.22),("C16",185.42,236.22)]{let f=if rf=="C13" || rf=="C14"{"Capacitor_SMD:C_0402_1005Metric"}else{C};let mpn=if rf=="C13" || rf=="C14"{"GRM155R71C104KA88D"}else{"GRM188R71C104KA01D"};let z=passive(s,"Device:C",rf,"100n / 16V",f,x,y,Rot::R0,mpn);rail(s,z.pin("1"),"VDD");rail(s,z.pin("2"),"GND");}
 let c=passive(s,"Device:C","C17","1u / 25V","Capacitor_SMD:C_0402_1005Metric",210.82,236.22,Rot::R0,"C1005X5R1E105K050BC");rail(s,c.pin("1"),"VDD");rail(s,c.pin("2"),"GND");
 for(rf,name,x)in[("TP6","DAC_SCLK",208.28),("TP7","LRCK",228.6),("TP8","PIEZO_A",248.92),("TP9","PIEZO_B",269.24)]{let t=test(s,rf,name,x,218.44);stub(s,t.pin("1"),name,5.08);}
 note(s,20.32,254.,"31.25 kHz Aligned I2S: RIGHT word = (DAC12 & 0x0FFF) << 2; LEFT word ignored.\nSet DAC to midpoint, wait 300 ms for VMID, then enable and ramp audio.\nC11 blocks DC; R8 discharges the transducer. R6/R7 isolate piezo capacitance.\nSee qualification requirements in the hardware README.");
 }
 // Root inter-sheet wiring. Supply is a global power net; control signals use actual hierarchy ports.
 let pp=b.sheet_pin_shaped(p,"POWER_OK",SheetSide::Right,15.24,LabelFlagShape::Output);
 for(i,name)in["LRCK","SCK","SDOUT","AUDIO_EN"].iter().enumerate(){let q=b.sheet_pin_shaped(r,name,SheetSide::Right,15.24+i as f64*10.16,LabelFlagShape::Output);let z=b.sheet_pin_shaped(a,name,SheetSide::Left,15.24+i as f64*10.16,LabelFlagShape::Input);b.wire(q,z);}
 let rp=b.sheet_pin_shaped(r,"POWER_OK",SheetSide::Left,60.96,LabelFlagShape::Input);b.wire(at(88.9,111.76),rp);
 let z=b.sheet_pin_shaped(a,"POWER_OK",SheetSide::Left,60.96,LabelFlagShape::Input);b.wires(&[pp,at(88.9,66.04),at(88.9,111.76),at(88.9,144.78),at(190.5,144.78),at(190.5,111.76),z]);b.tee(at(88.9,111.76));
 note(&mut b,25.4,27.94,"A1 — single-CR2032 BLE acoustic calibration source");note(&mut b,25.4,170.18,"Prototype: BLE host application required; no A2DP or Wi-Fi.\nUpload/cached playback and continuous ADPCM streaming. 31,250 Hz output; array capture remains 48 kHz.\nQuiet-room speech at about 1 m is a qualification target, not a guaranteed piezo specification.");
 b.save(&out,"cal-source-a1").expect("save");
}
