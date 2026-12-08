// Read-only inspection of the local JLCONE DFM page. No clicks or network mutations.
import fs from 'node:fs';
const targets=await (await fetch('http://127.0.0.1:9222/json/list')).json();
const target=targets.find(t=>t.type==='page'&&t.url.includes('/smt/dfm-result'));
if(!target) throw Error('DFM viewer not open');
const expr=fs.readFileSync(process.argv[2],'utf8');
const ws=new WebSocket(target.webSocketDebuggerUrl);
const result=await new Promise((resolve,reject)=>{
 const timer=setTimeout(()=>reject(Error('Read timeout')),20000);
 ws.onopen=()=>ws.send(JSON.stringify({id:1,method:'Runtime.evaluate',params:{expression:expr,returnByValue:true,awaitPromise:true}}));
 ws.onerror=reject;
 ws.onmessage=e=>{const m=JSON.parse(e.data);if(m.id===1){clearTimeout(timer);resolve(m);}};
});
ws.close();
if(result.error) throw Error(JSON.stringify(result.error));
if(result.result?.exceptionDetails)throw Error(JSON.stringify(result.result.exceptionDetails));
const value=result.result.result.value;
if(process.argv[3])fs.writeFileSync(process.argv[3],JSON.stringify(value,null,2)+'\n');
else console.log(JSON.stringify(value,null,2));
