function schedule(ctx,c){
 const v=ctx.values,w=writer(),{add,pending}=w;
 const accounted={screen:'Consent before screening',t1:'Pre-biopsy visit',t2:'Pathology and tamoxifen',t3:'Cell viability gate',t4:'Assigned-arm assay review',tamoxifen:'Day-before-IV stop',
 cycles:'Thirteen explicit schedules',weeklies:'Days within actual cycle',topotecan:'Five days',reg13:'Interval conflict pending',reg9:'Platinum discrepancy pending',reg1:'Heading discrepancy pending',
 window:'Friday exception',late_cycles:'Unknown rebase rule',count:'Explicit preview, not clinical maximum',stop:'Recorded/imaging progression only',imaging:'Independent time grid',image_anchor:'Unspecified origin pending',follow_end:'Conflicting endpoint pending',
 phone:'Actual F10 calendar anchor',reuse:'Recent result reuse',reuse_t2:'28 versus 30 days pending',labs:'Cycle-specific procedures',cardiac:'Anthracycline monitoring',hearing:'Investigator periodicity',withdraw:'Unmapped Visit 12'};
 for(const id of ['t1','t2','t3','t4']){
   if(id==='t3'&&!v.viable){pending(id,'Cannot randomize without a viable/growing specimen','visit',['t3']);continue;}
   if(v[id])add(id,id.toUpperCase()+' workflow visit','visit',[id],v[id]);
   else {pending(id,'Enter '+id+' date; no gap is specified','visit',[id]);w.questions.push(question(id,'Enter '+id+' date','date','runtime',[id]));}
 }
 if(v.t1)add('t1.exam','Examination/vitals if indicated; reuse qualifying prior result','instruction',['reuse'],v.t1,{parent:'t1',details:{reused:v.last_exam!=null&&v.last_exam>=c.days(v.t1,-30)&&v.last_exam<=v.t1}});
 pending('t2.exam','Resolve T2 examination reuse threshold','instruction',['reuse_t2']);
 if(v.arm==='assay'&&v.viable){add('assay.release','Request release of the ChemoID result for the assay arm','task',['t3'],v.t3||null);add('assay.review','Review assay result','instruction',['t4'],v.t4||null);}
 add('tamoxifen.stop','Stop tamoxifen the day before IV chemotherapy','task',['tamoxifen'],c.days(v.first,-1));
 let stop=null,progression=null;
 for(const x of v.events){if(!x.date)throw Error('Event date required');
  if(['progression','toxicity_stop','withdrawal'].includes(x.type)){if(stop==null||x.date<stop)stop=x.date;if(x.type==='progression')progression=x.date;}
  else if(x.type!=='ca125_rise')throw Error('Unknown event');}
 const plans={1:[28,[[1,'PLD']]],2:[21,[[1,'Docetaxel']]],3:[28,[[1,'Paclitaxel'],[8,'Paclitaxel'],[15,'Paclitaxel']]],4:[21,[[1,'Carboplatin']]],
  5:[21,[[1,'Cisplatin']]],6:[21,[[1,'Gemcitabine'],[8,'Gemcitabine']]],7:[21,[[1,'Topotecan'],[2,'Topotecan'],[3,'Topotecan'],[4,'Topotecan'],[5,'Topotecan']]],
  8:[21,[[1,'Gemcitabine'],[1,'Carboplatin'],[8,'Gemcitabine']]],9:[28,[[1,'Gemcitabine'],[1,'Cisplatin'],[15,'Gemcitabine'],[15,'Platinum: clarify']]],
  10:[28,[[1,'PLD'],[1,'Carboplatin']]],11:[21,[[1,'Paclitaxel'],[1,'Carboplatin']]],12:[21,[[1,'Docetaxel'],[1,'Carboplatin']]],13:[null,[[1,'Paclitaxel'],[1,'Carboplatin']]]};
 const regimen=Number(v.regimen),plan=plans[regimen];let earlierDelay=false;
 for(let n=1;n<=v.preview_cycles;n++){
  const actual=(v.actual_cycles||[]).find(x=>x.key===String(n));
  const nominal=plan[0]?c.days(v.first,(n-1)*plan[0]):n===1?v.first:null;
  const t=actual?.date||nominal,unknown=n>1&&(regimen===13||earlierDelay);
  if(unknown)pending('cycle.'+n,'Cycle start requires interval/rebase clarification','visit',[regimen===13?'reg13':'late_cycles']);
  else add('cycle.'+n,'Cycle '+n+' (preview only)','visit',['cycles','window'],t,{earliest:c.days(t,-1),latest:c.days(t,c.weekdayOnOrAfter(t,5)===t?3:1),details:{preview_only:true}});
  const countByDay={};
  for(const [day,drug] of plan[1]){
   const k=countByDay[day]||0;countByDay[day]=k+1;const key='dose.c'+n+'.d'+day+'.'+k,date=t?c.days(t,day-1):null;
   const specific=regimen===9&&day===15&&k===1;
   if(unknown||specific||!v.viable)pending(key,drug+' requires clarified timing/eligibility','dose',unknown?[regimen===13?'reg13':'late_cycles']:specific?['reg9']:['t3'],{parent:'cycle.'+n});
   else add(key,drug+' administration','dose',['cycles','weeklies',...(regimen===7?['topotecan']:[])],date,{status:stop&&date>stop?'cancelled':'planned',parent:'cycle.'+n});
   if(!unknown&&day>1&&!specific)add('labs.c'+n+'.d'+day+'.'+k,'Weekly-regimen safety tests before this treatment','assessment',['labs'],null,{earliest:c.days(date,-3),latest:date});
  }
  if(actual&&actual.date!==nominal)earlierDelay=true;
 }
 if(regimen===1&&v.arm==='assay')pending('regimen1.platinum','Clarify whether the heading adds carboplatin','instruction',['reg1']);
 const weeks=[8,16,24,32,40,48,60,72,84];
 weeks.forEach((week,i)=>{
  const id='F'+(i+1),candidate=v.imaging_reference?c.days(v.imaging_reference,week*7):null;
  if(progression&&candidate&&candidate>progression)add(id,'Imaging discontinued after confirmed progression','visit',['stop'],candidate,{status:'cancelled'});
  else pending(id,'Imaging visit: source-approved week-zero anchor required','visit',['image_anchor']);
  if(candidate)add('candidate.'+id,'Candidate only if the nominated imaging anchor is approved','instruction',['imaging'],candidate,{earliest:c.days(candidate,-7),latest:c.days(candidate,7)});
 });
 pending('F10','Resolve 96 weeks / 18 months / maximum duration','visit',['follow_end']);
 for(const months of [6,12]){if(v.f10_actual)add('call.'+months+'m','Survival telephone call','task',['phone'],c.months(v.f10_actual,months));else pending('call.'+months+'m','Actual F10 date required for survival call','task',['phone']);}
 if([1,10].includes(regimen)){add('lvef.baseline','Baseline LVEF before anthracycline','assessment',['cardiac'],null,{latest:v.first});add('lvef.12w','LVEF twelve weeks after therapy start','assessment',['cardiac'],c.days(v.first,84));}
 if([5,9].includes(regimen))add('audiometry','Baseline and investigator-selected periodic audiometry','instruction',['hearing']);
 if(stop)pending('early.termination','Clarify the undefined Follow-up Visit 12 early-termination package','visit',['withdraw']);
 add('toxicity.instructions','Use the selected-drug toxicity table and recorded investigator decisions; no guessed dose modifications','instruction',['count']);
 return {rows:w.rows,questions:w.questions,accounted};
}
