function schedule(ctx, core) {
  const v = ctx.values, rows = [], questions = [];
  const accounted = {R1:'Calendar anniversaries',R2:'Explicit business-day calendar',R3:'Independent final safety visit',
    R4:'Carryover only to next attended infusion',R5:'Consecutive misses stop treatment only',R6:'Conditional home visits',R7:'Typed preparations and samples'};
  const add = (key,label,category,rules,date=null,extra={}) => rows.push({key,label,category,rules,date,
    explanation:label,...extra});
  if (!v.start) {
    for (const rule of Object.keys(accounted)) add('pending.'+rule, accounted[rule], 'instruction',[rule],null,{status:'pending'});
    return {rows,questions,accounted};
  }
  const allRules = ['R1','R4','R5','R7'];
  if (v.history == null) {
    add('pending.history','Infusion history is not confirmed','instruction',allRules,null,{status:'pending'});
    add('final','Final safety visit','visit',['R3'],core.weekdayOnOrAfter(core.days(v.start,209),1));
    return {rows,questions,accounted};
  }
  if (v.calendar == null) questions.push({id:'calendar',text:'Supply the applicable holiday calendar and version',
    scope:'site',rules:['R2'],kind:'calendar'});
  const history = {};
  for (const h of v.history) {
    if (!/^inf\.[0-6]$/.test(h.key) || !['done','missed'].includes(h.status)) throw Error('Invalid infusion history');
    if (h.status==='done' && !h.date) throw Error('Actual administration date is required');
    history[h.key] = h;
  }
  let misses = 0, stopped = false, carry = false;
  for (let n=0;n<7;n++) {
    const key='inf.'+n, nominal=core.months(v.start,n), h=history[key];
    if (stopped && h?.status==='done') throw Error('Recorded infusion contradicts prior treatment stop');
    const missed=h?.status==='missed';
    const date=h?.status==='done'?h.date:nominal;
    add(key,'Infusion '+n,'visit',allRules,date,{status:stopped||missed?'cancelled':h?'done':'planned',
      ...(n?{earliest:core.days(nominal,-5),latest:core.days(nominal,5)}:{})});
    if (stopped) continue;
    if (missed) { misses++;carry=true;if(misses>=2)stopped=true;continue; }
    misses=0;
    add('lab.'+n,'Standard safety sample','assessment',['R7'],date,{parent:key});
    add('prep.'+n,'Complete preparation before infusion','preparation',['R7'],date,{parent:key});
    if(carry) {add('carry.'+n,'Additional safety sample from missed infusion','assessment',['R4'],date,{parent:key});carry=false;}
    if(v.far==null) add('home.'+n,'Home visit: residence distance required','visit',['R6'],null,{status:'pending'});
    else if(v.far) add('home.'+n,'Home visit','visit',['R6'],core.days(date,3));
    if(v.calendar==null) add('call.'+n,'Results telephone call','task',['R2'],null,{status:'pending'});
    else add('call.'+n,'Results telephone call','task',['R2'],null,
      {earliest:core.businessDays(date,1,v.calendar),latest:core.businessDays(date,3,v.calendar),details:{basis:h?'actual':'planned'}});
  }
  add('final','Final safety visit','visit',['R3'],core.weekdayOnOrAfter(core.days(v.start,209),1));
  return {rows,questions,accounted};
}
