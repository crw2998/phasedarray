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
 for l in ["Device","power","Connector","Switch","RF_Module","Transistor_FET"]{b.load_lib(l,&format!("/usr/share/kicad/symbols/{l}.kicad_sym"));}
 b.define("AND","SN74AUP1G08DCKR","U",&[
 Pin::new("1","A",-10.16,-2.54,Side::Left,E::Input),Pin::new("2","B",-10.16,2.54,Side::Left,E::Input),Pin::new("3","GND",0.,10.16,Side::Bottom,E::PowerIn),Pin::new("4","Y",10.16,0.,Side::Right,E::Output),Pin::new("5","VDD",0.,-10.16,Side::Top,E::PowerIn)],vec![rect_filled(-7.62,-7.62,7.62,7.62)]);
 b.define("SUPERVISOR","TPS3839L30DBZR","U",&[
 Pin::new("1","GND",0.,10.16,Side::Bottom,E::PowerIn),Pin::new("2","POWER_OK",12.7,0.,Side::Right,E::Output),Pin::new("3","VDD",0.,-10.16,Side::Top,E::PowerIn)],vec![rect_filled(-10.16,-7.62,10.16,7.62)]);
 b.define("BUCK_BOOST","TPS63900DSKR","U",&[
 Pin::new("10","VIN",-25.4,-12.7,Side::Left,E::PowerIn),Pin::new("1","EN",-25.4,-5.08,Side::Left,E::Input),Pin::new("2","SEL",-25.4,2.54,Side::Left,E::Input),
 Pin::new("3","CFG1",-17.78,25.4,Side::Bottom,E::Passive).with_len(10.16),Pin::new("4","CFG2",0.,25.4,Side::Bottom,E::Passive).with_len(10.16),Pin::new("5","CFG3",17.78,25.4,Side::Bottom,E::Passive).with_len(10.16),
 Pin::new("6","VOUT",25.4,-12.7,Side::Right,E::PowerOut),Pin::new("7","LX2",5.08,-25.4,Side::Top,E::Passive).with_len(10.16),Pin::new("9","LX1",-5.08,-25.4,Side::Top,E::Passive).with_len(10.16),
 Pin::new("8","GND",-5.08,35.56,Side::Bottom,E::PowerIn).with_len(20.32),Pin::new("11","EP",5.08,35.56,Side::Bottom,E::PowerIn).with_len(20.32)],vec![rect_filled(-22.86,-15.24,22.86,15.24)]);
 b.define("I2S_AMP","MAX98360AEFB+T","U",&[
 Pin::new("9","DAI0 / BCLK",-20.32,-10.16,Side::Left,E::Input),Pin::new("10","DAI1 / LRCLK",-20.32,0.,Side::Left,E::Input),Pin::new("8","DAI2 / DIN",-20.32,10.16,Side::Left,E::Input),Pin::new("6","EN",-20.32,20.32,Side::Left,E::Input),
 Pin::new("7","GAIN_SLOT",0.,30.48,Side::Bottom,E::Input),Pin::new("4","VDD",0.,-30.48,Side::Top,E::PowerIn),Pin::new("1","GND",-5.08,30.48,Side::Bottom,E::PowerIn),Pin::new("5","GND",5.08,30.48,Side::Bottom,E::PowerIn),
 Pin::new("3","OUTP",20.32,-5.08,Side::Right,E::Output),Pin::new("2","OUTN",20.32,5.08,Side::Right,E::Output)],vec![rect_filled(-17.78,-25.4,17.78,25.4)]);
}
fn main(){
 let out=PathBuf::from(std::env::args().nth(1).unwrap_or_else(||"hardware".into()));
 let mut b=Builder::new("Live BLE acoustic calibration source — A2");defs(&mut b);
 let p=b.sheet("Cell supply","power",SheetRect::new(25.4,50.8,50.8,50.8));
 let r=b.sheet("BLE controller","radio",SheetRect::new(101.6,50.8,63.5,88.9));
 let a=b.sheet("Speaker output","audio",SheetRect::new(203.2,50.8,63.5,76.2));
 {
 let s=b.sheet_body(p);
 note(s,25.4,20.32,"High-drain CR2032R supply; regulated 3.2 V");
 let bt=passive(s,"Device:Battery_Cell","BT1","CR2032R / BC-2003","Battery:BatteryHolder_MPD_BC2003_1x2032",40.64,60.96,Rot::R0,"BC-2003");rail(s,bt.pin("2"),"GND");
 let sw=s.place_with(Place::real("Switch:SW_SPDT","S1","PCM12SMTR","Button_Switch_SMD:SW_SPDT_PCM12",71.12,50.8).field("MPN","PCM12SMTR"));
 s.wires(&[bt.pin("1"),at(40.64,50.8),sw.pin("2")]);s.no_connect(sw.pin("3"));
 let q=s.place_with(Place::real("Transistor_FET:Q_PMOS_GSD","Q1","DMP1045U-7","Package_TO_SOT_SMD:SOT-23",101.6,50.8).rot(Rot::R90).field("MPN","DMP1045U-7").ref_at(0.,-17.78).value_at(0.,-13.97));
 let(sx,sy)=xy(sw.pin("1"));let(_,qy)=xy(q.pin("3"));s.wires(&[sw.pin("1"),at(sx+7.62,sy),at(sx+7.62,qy),q.pin("3")]);rail(s,q.pin("1"),"GND");rail(s,q.pin("2"),"+BATT");
 for (n,p)in[("#FLG01",q.pin("2")),("#FLG02",bt.pin("2"))]{let(x,y)=xy(p);s.place_real("power:PWR_FLAG",n,"PWR_FLAG","",x,y);}
 let boost=s.place_with(Place::part("BUCK_BOOST","U3","TPS63900DSKR","CalSource:WSON-10-1EP_TI_DSK",172.72,66.04).field("MPN","TPS63900DSKR").ref_at(0.,-42.).value_at(0.,-38.).datasheet("https://www.ti.com/lit/ds/symlink/tps63900.pdf"));
 rail(s,boost.pin("10"),"+BATT");let(x,y)=xy(boost.pin("10"));let(_,ey)=xy(boost.pin("1"));s.wires(&[boost.pin("10"),at(x-7.62,y),at(x-7.62,ey),boost.pin("1")]);s.tee(boost.pin("10"));s.wires(&[boost.pin("2"),at(137.16,68.58),at(137.16,53.34),boost.pin("10")]);s.tee(boost.pin("10"));rail(s,boost.pin("6"),"VDD");for n in["8","11"]{rail(s,boost.pin(n),"GND");}
 let l=passive(s,"Device:L","L3","2u2 / 3.5A","Inductor_SMD:L_Coilcraft_XxL4020",172.72,30.48,Rot::R90,"XFL4020-222MEC");
 let (x,_y)=xy(boost.pin("9"));s.wires(&[boost.pin("9"),at(x,30.48),l.pin("1")]);let(x,_y)=xy(boost.pin("7"));s.wires(&[boost.pin("7"),at(x,30.48),l.pin("2")]);
 for(rf,n,val,mpn,x)in[("R3","3","30k1 / 1%","RC0402FR-0730K1L",137.16),("R4","4","1k87 / 1%","RC0402FR-071K87L",172.72),("R5","5","13k3 / 1%","RC0402FR-0713K3L",208.28)]{
 let z=passive(s,"Device:R",rf,val,"Resistor_SMD:R_0402_1005Metric",x,119.38,Rot::R0,mpn);let(px,_py)=xy(boost.pin(n));s.wires(&[boost.pin(n),at(px,106.68),at(x,106.68),z.pin("1")]);rail(s,z.pin("2"),"GND");}
 for(rf,x)in[("C1",30.48),("C2",55.88),("C3",81.28)]{let c=passive(s,"Device:C",rf,"100u / 6.3V","Capacitor_SMD:C_1210_3225Metric",x,119.38,Rot::R0,"GRM32ER60J107ME20L");rail(s,c.pin("1"),"+BATT");rail(s,c.pin("2"),"GND");}
 let c=passive(s,"Device:C","C18","10u / 6.3V",C,106.68,119.38,Rot::R0,"GRM188R60J106ME47D");rail(s,c.pin("1"),"+BATT");rail(s,c.pin("2"),"GND");
 cap(s,"C9","22u / 6.3V","GRM188R60J226MEA0D",238.76,60.96);
 for(rf,x)in[("C10",233.68),("C11",259.08),("C12",284.48)]{let c=passive(s,"Device:C_Polarized",rf,"330u / 6.3V","Capacitor_Tantalum_SMD:CP_EIA-7343-31_Kemet-D",x,119.38,Rot::R0,"6TPE330MIL");rail(s,c.pin("1"),"VDD");rail(s,c.pin("2"),"GND");}
 let u=s.place_with(Place::part("SUPERVISOR","U2","TPS3839L30DBZR","Package_TO_SOT_SMD:SOT-23",66.04,190.5).field("MPN","TPS3839L30DBZR").datasheet("https://www.ti.com/lit/ds/symlink/tps3839.pdf"));rail(s,u.pin("3"),"VDD");rail(s,u.pin("1"),"GND");s.wire(u.pin("2"),at(101.6,190.5));s.hier_label(at(101.6,190.5),"POWER_OK",LabelFlagShape::Output);cap(s,"C15","100n / 16V","GRM188R71C104KA01D",116.84,195.58);
 let rt=passive(s,"Device:R","R6","200k / 1%",R,172.72,172.72,Rot::R0,"RC0603FR-07200KL");let rb=passive(s,"Device:R","R7","100k / 1%",R,172.72,205.74,Rot::R0,"RC0603FR-07100KL");rail(s,rt.pin("1"),"+BATT");rail(s,rb.pin("2"),"GND");s.wires(&[rt.pin("2"),at(172.72,187.96),rb.pin("1")]);s.tee(at(172.72,187.96));
 let cf=passive(s,"Device:C","C17","10n / C0G",C,205.74,205.74,Rot::R0,"GRM1885C1H103JA01D");s.wires(&[at(172.72,187.96),at(205.74,187.96),at(233.68,187.96)]);s.wire(at(205.74,187.96),cf.pin("1"));s.tee(at(205.74,187.96));rail(s,cf.pin("2"),"GND");s.hier_label(at(233.68,187.96),"VBAT_ADC",LabelFlagShape::Output);
 for(rf,name,x,y)in[("TP1","VDD",254.,160.02),("TP2","GND",279.4,160.02),("TP11","+BATT",254.,223.52)]{let t=test(s,rf,name,x,y);rail(s,t.pin("1"),name);}
 let t=test(s,"TP12","VBAT_ADC",279.4,223.52);stub(s,t.pin("1"),"VBAT_ADC",7.62);s.label(at(205.74,187.96),"VBAT_ADC");
 for it in &mut s.file.items{if let kicad_sch::SchItem::Symbol(x)=it{if x.field(kicad_sch::FieldT::Reference).map(|f|f.text.text.starts_with("#FLG")).unwrap_or(false){if let Some(f)=x.field_mut(kicad_sch::FieldT::Value){f.text.visible=false;}}}}
 note(s,25.4,246.38,"SEL = VIN: 3.2 V, input current limit = 25 mA nominal. SEL-low fallback = 3.0 V.\nUse specified CR2032R cells; qualify loaded voltage and runtime. Never charge the cell.\nPOWER_OK gates audio at 2.63 V nominal. Faults require an explicit software restart.");
 }
 {
 let s=b.sheet_body(r);
 note(s,25.4,20.32,"BLE custom audio service; 31,250 samples/s hardware clock");
 let u=s.place_with(Place::real("RF_Module:MDBT42Q-512K","U1","MDBT42Q-512KV2","RF_Module:Raytac_MDBT42Q",101.6,91.44).field("MPN","MDBT42Q-512KV2").ref_at(0.,-57.15).value_at(0.,-62.23).datasheet("https://www.raytac.com/upload/download_files/38a8a4a0aff945d8484507d60058109b.pdf"));
 let used=["1","2","7","9","10","11","12","13","14","24","25","26","27","28","35","36","37","39"];
 for(n,_)in u.pin_list(){if !used.contains(&n.as_str()){s.no_connect(u.pin(&n));}}
 for n in ["1","12","24","39"] {rail(s,u.pin(n),"GND");}s.power_on_pin_len("VDD",u.pin("11"),7.62);
 stub(s,u.pin("2"),"POWER_OK",20.32);stub(s,u.pin("7"),"VBAT_ADC",-15.24);
 let pg=at(205.74,83.82);s.hier_label(pg,"POWER_OK",LabelFlagShape::Input);stub(s,pg,"POWER_OK",12.7);let raw=at(205.74,91.44);s.hier_label(raw,"VBAT_ADC",LabelFlagShape::Input);stub(s,raw,"VBAT_ADC",12.7);let pgtest=test(s,"TP10","POWER_OK",233.68,111.76);stub(s,pgtest.pin("1"),"POWER_OK",7.62);
 for(n,name)in[("25","LRCK"),("26","SCK"),("27","SDOUT"),("28","AUDIO_EN"),("35","RESET"),("36","SWDCLK"),("37","SWDIO")]{stub(s,u.pin(n),name,if xy(u.pin(n)).0<101.6{-10.16}else{10.16});}
 let l1=passive(s,"Device:L","L1","10u / 0.2A","Inductor_SMD:L_0603_1608Metric",38.1,66.04,Rot::R0,"LQM18PN100MFRL");
 let l2=passive(s,"Device:L","L2","15n","Inductor_SMD:L_0402_1005Metric",38.1,86.36,Rot::R0,"LQG15HS15NJ02D");
 let(x,y)=xy(u.pin("10"));s.wire(u.pin("10"),at(x,y-7.62));s.label(at(x,y-7.62),"DCC");stub(s,l1.pin("1"),"DCC",-7.62);s.wire(l1.pin("2"),l2.pin("1"));
 stub(s,l2.pin("2"),"DEC4",-7.62);let(x,y)=xy(u.pin("9"));s.wire(u.pin("9"),at(x,y-12.7));s.label(at(x,y-12.7),"DEC4");
 let dec=passive(s,"Device:C","C4","1u / 16V",C,38.1,116.84,Rot::R0,"GRM188R71C105KA12D");stub(s,dec.pin("1"),"DEC4",-7.62);rail(s,dec.pin("2"),"GND");
 cap(s,"C5","10u / 6.3V","GRM188R60J106ME47D",66.04,139.7);cap(s,"C6","100n / 16V","GRM188R71C104KA01D",88.9,139.7);
 let xt=passive(s,"Device:Crystal","Y1","32.768k / CL6p","Crystal:Crystal_SMD_2012-2Pin_2.0x1.2mm",124.46,152.4,Rot::R0,"ABS06-32.768KHZ-6-T");
 for(n,name)in[("13","XL1"),("14","XL2")]{stub(s,u.pin(n),name,-15.24);}stub(s,xt.pin("1"),"XL1",-7.62);stub(s,xt.pin("2"),"XL2",7.62);
 for(rf,name,x)in[("C7","XL1",109.22),("C8","XL2",139.7)]{let c=passive(s,"Device:C",rf,"9p / C0G","Capacitor_SMD:C_0402_1005Metric",x,172.72,Rot::R0,"GRM1555C1H9R0DA01D");stub(s,c.pin("1"),name,if x<120.{-7.62}else{7.62});rail(s,c.pin("2"),"GND");}
 for(rf,name,x)in[("TP3","SWDCLK",187.96),("TP4","SWDIO",210.82),("TP5","RESET",233.68)]{let t=test(s,rf,name,x,147.32);stub(s,t.pin("1"),name,7.62);}
 let pd=passive(s,"Device:R","R1","100k",R,203.2,111.76,Rot::R0,"RC0603FR-07100KL");stub(s,pd.pin("1"),"AUDIO_EN",7.62);rail(s,pd.pin("2"),"GND");
 for(i,name)in["LRCK","SCK","SDOUT","AUDIO_EN"].iter().enumerate(){let p=at(205.74,45.72+i as f64*7.62);s.hier_label(p,name,LabelFlagShape::Output);stub(s,p,name,12.7);}
 note(s,177.8,172.72,"SWD pads: target-powered only.\nVREF = TP1; GND = TP2.\nLive stream with credit pacing.\nCached chirps remain optional.");
 }
 {
 let s=b.sheet_body(a);
 note(s,25.4,20.32,"Broadband dynamic speaker; live I2S audio");
 for(i,name)in["LRCK","SCK","SDOUT","AUDIO_EN","POWER_OK"].iter().enumerate(){let p=at(25.4,45.72+i as f64*7.62);s.hier_label(p,name,LabelFlagShape::Input);stub(s,p,name,12.7);}
 let amp=s.place_with(Place::part("I2S_AMP","U4","MAX98360AEFB+T","CalSource:FC2QFN-10_2x2mm_P0.5mm",152.4,101.6).field("MPN","MAX98360AEFB+T").ref_at(0.,-39.37).value_at(0.,-35.56).datasheet("https://www.analog.com/media/en/technical-documentation/data-sheets/MAX98360A-MAX98360D.pdf"));
 for(n,name)in[("9","SCK"),("10","LRCK"),("8","SDOUT")]{stub(s,amp.pin(n),name,-10.16);}rail(s,amp.pin("4"),"VDD");for n in["1","5"]{s.power_on_pin_len("GND",amp.pin(n),if n=="1"{7.62}else{12.7});}
 let gain=passive(s,"Device:R","R2","100k / 1%",R,152.4,154.94,Rot::R0,"RC0603FR-07100KL");s.wire(amp.pin("7"),gain.pin("1"));rail(s,gain.pin("2"),"GND");
 let gate=s.place_with(Place::part("AND","U5","SN74AUP1G08DCKR","Package_TO_SOT_SMD:SOT-353_SC-70-5",81.28,190.5).field("MPN","SN74AUP1G08DCKR"));rail(s,gate.pin("5"),"VDD");rail(s,gate.pin("3"),"GND");stub(s,gate.pin("1"),"AUDIO_EN",-10.16);stub(s,gate.pin("2"),"POWER_OK",-10.16);stub(s,gate.pin("4"),"AMP_RUN",10.16);stub(s,amp.pin("6"),"AMP_RUN",-10.16);
 let ls=s.place_with(Place::real("Device:Speaker","LS1","AS01508MR-6-R","CalSource:AS01508MR_CaseMounted_2Wire",251.46,101.6).field("MPN","AS01508MR-6-R").field("Assembly","Hand-fit in acoustic case; two short wires").fields_beside(Side::Right));
 let(_,yp)=xy(ls.pin("1"));let(_,yn)=xy(ls.pin("2"));s.wires(&[amp.pin("3"),at(233.68,96.52),at(233.68,yp),ls.pin("1")]);s.label(at(208.28,96.52),"SPK_P");s.wires(&[amp.pin("2"),at(228.6,106.68),at(228.6,yn),ls.pin("2")]);s.label(at(208.28,106.68),"SPK_N");
 cap(s,"C13","10u / 6.3V","GRM188R60J106ME47D",187.96,190.5);cap(s,"C14","100n / 16V","GRM188R71C104KA01D",213.36,190.5);cap(s,"C16","100n / 16V","GRM188R71C104KA01D",238.76,190.5);
 for(rf,name,x)in[("TP6","SCK",66.04),("TP7","LRCK",91.44),("TP8","SPK_P",116.84),("TP9","SPK_N",142.24),("TP13","SDOUT",167.64),("TP14","AMP_RUN",193.04),("TP15","AUDIO_EN",218.44)]{let t=test(s,rf,name,x,231.14);stub(s,t.pin("1"),name,7.62);}
 note(s,25.4,259.08,"31.25 kHz standard I2S, 16-bit stereo; configuration A selects LEFT. Gain = -3 dB.\nLimit reconstructed baseband to 250 mVrms and 750 mV peak after resampling/EQ.\nBoth speaker terminals are PWM outputs. Use differential probing; neither terminal is GND.");
 }
 let pp=b.sheet_pin_shaped(p,"POWER_OK",SheetSide::Right,15.24,LabelFlagShape::Output);
 let adc=b.sheet_pin_shaped(p,"VBAT_ADC",SheetSide::Right,25.4,LabelFlagShape::Output);
 for(i,name)in["LRCK","SCK","SDOUT","AUDIO_EN"].iter().enumerate(){let q=b.sheet_pin_shaped(r,name,SheetSide::Right,15.24+i as f64*10.16,LabelFlagShape::Output);let z=b.sheet_pin_shaped(a,name,SheetSide::Left,15.24+i as f64*10.16,LabelFlagShape::Input);b.wire(q,z);}
 let rp=b.sheet_pin_shaped(r,"POWER_OK",SheetSide::Left,60.96,LabelFlagShape::Input);b.wire(at(88.9,111.76),rp);
 let ap=b.sheet_pin_shaped(r,"VBAT_ADC",SheetSide::Left,71.12,LabelFlagShape::Input);b.wires(&[adc,at(93.98,76.2),at(93.98,121.92),ap]);
 let z=b.sheet_pin_shaped(a,"POWER_OK",SheetSide::Left,60.96,LabelFlagShape::Input);b.wires(&[pp,at(88.9,66.04),at(88.9,111.76),at(88.9,149.86),at(190.5,149.86),at(190.5,111.76),z]);b.tee(at(88.9,111.76));
 note(&mut b,25.4,27.94,"A2 — live BLE acoustic calibration source");note(&mut b,25.4,177.8,"Live streamed arbitrary sounds and spoken instructions; cached chirps optional.\nOne specified CR2032R, 3.2 V regulated rail, front-facing dynamic speaker in sealed case.\nCustom BLE host application required. Array capture remains 48 kHz.");
 b.save(&out,"cal-source-a2").expect("save");
}
