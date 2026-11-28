function schedule(ctx,c) {
  const v=ctx.values,w=writer(),{add,pending}=w,b=v.baseline;
  const accounted={version:'Amendment identity',india_cap:'Revised national cap',grid:'Fixed baseline grid',dose:'Six blinded administrations',rerand:'Authorized reassignment gate',stop:'Separate treatment and follow-up tracks',study_stop:'Full study withdrawal',
    early_date:'Conditional early target from actual last administration',early_scope:'Unresolved coexistence',late_eos:'Competing EOS bases',diary:'Negative-day/endpoint question',table_tests:'Table marks',
    exam:'Investigator instruction',weight:'Conflicting extra weight visits',pregtests:'FOCBP condition',stool:'Strict AND/greater-than criterion',covid:'Conflicting applicability',coag:'Three named visits',
    clock:'Explicit clocks only',nondose_pk:'Samples retained; no invented dose',order:'Procedure order',pregnancy:'Treatment stop with safety follow-up',blinding:'No assignment disclosure'};
  let drugStop=null,studyStop=null,preg=false;
  const rerandDate=c.days(b,84);
  for(const x of v.events){if(!x.date)throw Error('Event date required');
    if(['treatment_stop','pregnancy','unblinding'].includes(x.type)){if(drugStop==null||x.date<drugStop)drugStop=x.date;if(x.type==='pregnancy')preg=true;}
    else if(['study_withdrawal','death'].includes(x.type)){if(studyStop==null||x.date<studyStop)studyStop=x.date;}
    else throw Error('Unknown source event');}
  const before=drugStop!=null&&drugStop<rerandDate;
  const allWeeks=[0,2,4,8,12,16,20,24,32,40],dosing=[0,4,8,12,16,20];
  let lateFinal=null;
  for(const x of v.actual_doses||[])if(x.key==='w20'&&x.date!==c.days(b,140))lateFinal=x.date;
  if(v.screening){
    if(v.screening<c.days(b,-28)||v.screening>=b)throw Error('Screening outside ordinary source range; an approved repeat is a separate workflow');
    add('screen','Screening','visit',['grid'],v.screening);
    ['Informed consent before procedures','Eligibility','Demographics and medical history','Height and weight','Full physical examination','Viral serology','Vitals and ECG','Hematology, chemistry and urinalysis'].forEach((name,i)=>add('screen.test.'+i,name,'assessment',['table_tests'],v.screening,{parent:'screen'}));
    if(v.wocbp)add('screen.pregnancy','Serum pregnancy','assessment',['pregtests'],v.screening,{parent:'screen',details:{method:'serum'}});
    add('coag.screen','Coagulation','assessment',['coag'],v.screening,{parent:'screen'});
    if(v.parasite_risk==null||v.eosinophils_uln==null){pending('screen.stool','Await both parasite-risk and eosinophil facts','assessment',['stool'],{parent:'screen'});
      for(const id of ['parasite_risk','eosinophils_uln'])if(v[id]==null)w.questions.push(question(id,'Enter '+id,id==='parasite_risk'?'boolean':'number','runtime',['stool']));}
    else if(v.parasite_risk&&v.eosinophils_uln>2)add('screen.stool','Stool ova and parasite test','assessment',['stool'],v.screening,{parent:'screen'});
    pending('screen.covid','Resolve conditional versus unconditional COVID wording','assessment',['covid']);
  }
  pending('prebaseline.diary','Resolve prebaseline negative-day convention; twice-daily diary requirements retained','instruction',['diary']);
  for(const week of allWeeks){
    const id='w'+week,date=c.days(b,week*7),visit='visit.'+id,win=week===0?null:week<=12?3:week<=24?5:7;
    const stopped=studyStop!=null&&date>studyStop,eosPending=week===40&&lateFinal!=null;
    if(stopped){add(visit,'Study visit no longer attended after full withdrawal','visit',['study_stop'],date,{status:'cancelled'});continue;}
    if(eosPending){pending(visit,'EOS awaits fixed-week versus actual-dose clarification','visit',['late_eos']);
      add('eos.bases','Competing EOS dates for review','instruction',['grid'],null,{details:{fixed:date,actual_based:c.days(lateFinal,140)}});}
    else add(visit,'Week '+week,'visit',['grid'],date,{...(win?{earliest:c.days(date,-win),latest:c.days(date,win)}:{}),details:{modality:week===32?'phone':'site',window_stated:win!==null}});
    function assessment(key,label,rules=['table_tests'],extra={}){
      if(eosPending)pending(key,label,'assessment',['late_eos'],{parent:visit,...extra});
      else add(key,label,'assessment',rules,date,{parent:visit,...extra});
    }
    assessment('ae.'+id,'AE/SAE review');assessment('meds.'+id,'Concomitant medication review');
    if(week===32)continue;
    assessment('vitals.'+id,'Vital signs after at least five minutes rest');
    add('exam.'+id,'Abbreviated examination as clinically indicated by investigator','instruction',['exam'],null,{parent:visit});
    if([0,4,8,12,16,20].includes(week))assessment('weight.'+id,'Body weight');
    else pending('weight.'+id,'Resolve weight table versus narrative','assessment',['weight'],{parent:visit});
    if([0,12,24,40].includes(week))assessment('ecg.'+id,'12-lead ECG after five minutes rest');
    if([0,4,12,24].includes(week))assessment('labs.'+id,'Hematology, chemistry and urinalysis');
    if([12,24].includes(week))assessment('coag.'+id,'Coagulation',['coag']);
    if(v.wocbp&&[0,4,8,12,16,20,24].includes(week))assessment('preg.'+id,'Urine pregnancy',['pregtests'],{details:{method:'urine'}});
    if(week<=24&&!(before&&week>12)){
      assessment('diary.'+id,'Review twice-daily e-diary');if(week!==2)assessment('dlqi.'+id,'DLQI');
    }
    if([0,4,12,20,24,40].includes(week)){
      assessment('pk.'+id,'PK and PD samples');assessment('immuno.'+id,'Immunogenicity sample');
      const time=(v.dose_times||[]).find(x=>x.key===id);
      if(!dosing.includes(week))pending('clock.'+id,'Predose PK/PD clock has no dose at this visit','task',['nondose_pk'],{parent:visit});
      else if(time?.planned)add('clock.'+id,'PK/PD before planned dose','task',['clock'],null,{earliest:c.minutes(time.planned,-120),latest:c.minutes(time.planned,0),parent:visit});
      else pending('clock.'+id,'Enter planned dose clock for PK/PD window','task',['clock'],{parent:visit});
    }
    if(dosing.includes(week)){
      if(drugStop!=null&&date>drugStop){add('dose.'+id,'Study treatment discontinued; follow-up retained','dose',['stop'],date,{status:'cancelled'});continue;}
      if(week>=12&&v.rerandomized!==true){pending('dose.'+id,'Await authorized Week 12 rerandomization','dose',['rerand']);
        if(!w.questions.some(q=>q.id==='rerandomized'))w.questions.push(question('rerandomized','Confirm authorized rerandomization','boolean','runtime',['rerand']));continue;}
      if(week===12)add('rerandomization','Authorized reassignment before dose; predose assessments belong to TP1','task',['rerand','order'],date);
      add('dose.'+id,'Blinded assigned study administration','dose',['dose','blinding'],date,{details:{injections:2}});
      const time=(v.dose_times||[]).find(x=>x.key===id);
      if(time?.actual)add('observe.'+id,'Observe at least sixty minutes after actual administration','task',['clock'],null,{earliest:c.minutes(time.actual,60)});
      else pending('observe.'+id,'Record actual administration time for observation minimum','task',['clock']);
    }
  }
  if(drugStop){
    pending('early.visit','Clarify early-EOS coexistence with continued follow-up','visit',['early_scope']);
    let last=null;for(const x of v.actual_doses||[])if(x.date<=drugStop&&(last==null||x.date>last))last=x.date;
    if(last)add('early.candidate','Candidate only if early-EOS workflow is approved','instruction',['early_date'],c.days(last,28),{earliest:c.days(last,21),latest:c.days(last,35)});
    else pending('early.candidate','Actual last dose is required before calculating the candidate early-EOS date','instruction',['early_date']);
  }
  if(preg)add('pregnancy.followup','Stop treatment; follow mother/child through outcome/term under applicable guidelines','instruction',['pregnancy']);
  add('order','Patient-reported outcomes first; vitals/ECG before blood; routine assessments before study administration','instruction',['order']);
  add('version','India amendment identity','instruction',['version'],null,{details:{version:'2.1'}});
  add('india.cap','National enrollment cap; visit dates unchanged','instruction',['india_cap'],null,{details:{limit:300}});
  return {rows:w.rows,questions:w.questions,accounted};
}
