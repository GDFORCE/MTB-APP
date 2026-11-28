function schedule(ctx, core) {
  const v=ctx.values, rows=[], questions=[];
  const accounted={R1:'First actual infusion',R2:'Second-period minimum gap and treatment stop',R3:'Twenty samples per administered period',
    R4:'Check-in at least twelve hours before dosing',R5:'Safety call from last dose',R6:'Independent AE recording cutoff'};
  const put=(key,label,category,rules,at=null,extra={})=>rows.push({key,label,category,rules,at,explanation:label,...extra});
  if(!v.first || v.history==null) {
    for(const r of Object.keys(accounted))put('pending.'+r,accounted[r],'instruction',[r],null,{status:'pending'});
    return {rows,questions,accounted};
  }
  const first=core.minutes(v.first,0),second=v.second?core.minutes(v.second,0):null;
  let stop=null;
  for(const e of v.history) {
    if(!['treatment_stop'].includes(e.type)||!e.at)throw Error('Explicit treatment-stop event required');
    const at=core.minutes(e.at,0);if(at<first)throw Error('Treatment stopped before the recorded first dose');
    if(stop==null||at<stop)stop=at;
  }
  const stopsSecond=stop!=null&&(second==null||stop<second);
  if(second && second<core.minutes(first,21*1440))throw Error('Second dose is earlier than the stated minimum');
  const offsets=[0,5,10,20,25,30,35,45,60,75,90,120,150,180,240,360,480,720,1440,2880];
  function period(n,start) {
    const key='period.'+n;
    put(key,'Period '+n+' infusion','visit',[n===1?'R1':'R2'],start,{details:{sample_count:20}});
    put('checkin.'+n,'Check-in deadline','task',['R4'],null,{latest:core.minutes(start,-720)});
    for(let i=0;i<offsets.length;i++) {
      const at=core.minutes(start,offsets[i]);
      put('pk.'+n+'.'+i,'PK sample '+i,'assessment',['R3'],i===0?null:at,
        {parent:key,earliest:i===0?core.minutes(start,-5):at,latest:i===0?at:core.minutes(at,2)});
    }
    put('site15.'+n,'Infusion-site check fifteen minutes after start','assessment',['R3'],core.minutes(start,15),{parent:key});
    put('infusion_end.'+n,'Infusion complete','instruction',['R3'],core.minutes(start,30),{parent:key});
  }
  period(1,first);
  if(stopsSecond)put('period.2','Period 2 stopped; safety follow-up remains','visit',['R2'],second,{status:'cancelled'});
  else if(second)period(2,second);
  else {
    questions.push({id:'second',text:'Enter the planned second infusion timestamp',kind:'instant',scope:'runtime',rules:['R2']});
    put('period.2','Period 2 date is not selected','visit',['R2'],null,{status:'pending'});
  }
  const last=stopsSecond?first:(second||null);
  if(last) {
    const follow=core.minutes(last,30*1440);
    put('safety.call','Safety telephone call','task',['R5'],follow);
    const next=v.next_chemo?core.minutes(v.next_chemo,0):null;
    put('ae.cutoff','Routine AE recording cutoff','task',['R6'],next?core.earliest([follow,next]):follow,
      {details:{ongoing_events:'Continue existing adverse-event follow-up until the stated outcome'}});
  } else {
    put('safety.call','Safety call awaits the final treatment date','task',['R5'],null,{status:'pending'});
    put('ae.cutoff','AE cutoff awaits the final treatment date','task',['R6'],null,{status:'pending'});
  }
  return {rows,questions,accounted};
}
