// Real database integration runner. Uses production replay and simulation, never trains.
const fs=require('node:fs');const path=require('node:path');
require('dotenv').config({path:path.resolve(__dirname,'../.env')});
const {ReplaySession}=require('../src/services/replay.session');
const db=require('../src/config/db');
const output=process.argv[2], model=process.argv[3];
if (!output || !model || fs.existsSync(output)) throw new Error('Provide unique output directory and model ID');
fs.mkdirSync(output,{recursive:true});
let last=-1, launched=false;
const socket={readyState:1,bufferedAmount:0,send(raw){
 const e=JSON.parse(raw);
 if(e.type==='candle' && Math.floor(e.sequence/1024)!==last){last=Math.floor(e.sequence/1024);process.stdout.write(`\rReplay ${e.sequence}/${e.total}`);}
 if(e.type==='status' && e.state==='complete' && !launched){
  launched=true;fs.writeFileSync(path.join(output,'signals.json'),JSON.stringify({model,range:session.range,signals:session.signals},null,2));
  session.command({action:'premium_simulation'});
 }
 if(e.type==='premium_result'){
  fs.writeFileSync(path.join(output,'report.json'),JSON.stringify(e.result,null,2));
  process.stdout.write('\nSimulation complete. Report saved.\n');session.stop(false);db.pool.end();
 }
 if(['error','premium_error'].includes(e.type)){
  fs.writeFileSync(path.join(output,'error.json'),raw);process.stderr.write(`\n${e.message}\n`);session.stop(false);db.pool.end();process.exitCode=1;
 }
}};
const session=new ReplaySession(socket);
process.stdout.write('Premium replay started...\n');
session.start({from_date:'2026-01-01',to_date:'2026-07-31',model_id:model,speed:'max'});
