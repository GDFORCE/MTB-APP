function schedule(ctx,core) {
  const v=ctx.values, rows=[], questions=[];
  const accounted={R1:'Actual-date chained cycles',R2:'ANC gate and weekly recheck',R3:'Explicit dose levels',R4:'Treatment stops preserve safety follow-up'};
  const put=(key,label,category,rules,date=null,extra={})=>rows.push({key,label,category,rules,date,explanation:label,...extra});
  if(v.history==null || !v.history.length) {
    for(const r of Object.keys(accounted))put('pending.'+r,accounted[r],'instruction',[r],null,{status:'pending'});
    if(v.history?.length===0)questions.push({id:'history',text:'Enter the preceding actual dose to anchor this cycle',scope:'runtime',rules:['R1','R4'],kind:'history'});
    return {rows,questions,accounted};
  }
  for(const h of v.history)if(!h.date||h.status!=='given')throw Error('Confirmed preceding administration required');
  const history=v.history.slice().sort((a,b)=>a.date.localeCompare(b.date));
  const last=history[history.length-1].date, n=history.length+1, planned=core.days(last,21);
  put('cycle.'+n,'Cycle '+n+' assessment','visit',['R1'],planned);
  const limits=['100','75','50'];
  const stopped=v.held_days!=null&&v.held_days>14;
  const below=v.grade!=null&&v.grade>=3&&v.level==='50';
  if(stopped||below) {
    put('dose.'+n,'Treatment discontinued','dose',['R4'],planned,{status:'cancelled'});
    put('safety.call','Safety call from last actual administration','task',['R4'],core.days(last,30));
    return {rows,questions,accounted};
  }
  for(const [id,kind,rules] of [['anc','number',['R2']],['grade','number',['R3']],['level','choice',['R3']],['held_days','number',['R4']]])
    if(v[id]==null)questions.push({id,text:'Enter '+id,scope:'runtime',kind,rules,...(id==='level'?{options:limits}:{})});
  if(questions.length||v.anc<1.5) {
    put('dose.'+n,'Dose held pending required results or count recovery','dose',['R2','R3','R4'],null,{status:'pending'});
    if(v.anc!=null&&v.anc<1.5)put('recheck.'+n,'Weekly count recheck','visit',['R2'],core.days(planned,7));
    return {rows,questions,accounted};
  }
  const index=limits.indexOf(v.level);
  if(index<0)throw Error('Unknown stated dose level');
  const level=limits[index+(v.grade>=3?1:0)];
  put('dose.'+n,'Synthetic study dose','dose',['R2','R3','R4'],planned,{details:{level:Number(level)}});
  return {rows,questions,accounted};
}
