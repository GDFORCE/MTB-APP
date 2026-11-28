function firstPassSchedule(ctx,c) {
  const v=ctx.values,w=writer(),{add,pending}=w;
  const accounted={screen:'Entered screening range',checkin:'Day-zero check-in deadline',dose:'Sequence and fixed source dose',gap:'Minimum interval',
    pk:'Serial samples',pk_window:'Two-minute post-start bound',site:'Infusion-start checks',vitals:'Routine points',half_vital:'Unresolved source conflict',
    assessments:'Screen/check-in/end tests',ecg2:'Before second admission',pregtests:'Serum/urine locations',xray:'Prior-result reuse',food:'Fasted/fed alternative',
    restrictions:'Exceptions kept',withdrawal:'Logged decision stops subsequent treatment',early_assessments:'Unspecified early package remains pending',
    preg_follow:'Source conflict pending',phone:'Independent last-dose contact',ae_cutoff:'Earlier chemotherapy cutoff',ae_ongoing:'Continued AE follow-up',cannula:'Infusion cannula only'};
  const first=c.minutes(v.first,0),second=v.second?c.minutes(v.second,0):null;
  if(second&&second<c.minutes(first,21*1440))throw Error('Dose interval below protocol minimum');
  const d1=v.first.slice(0,10);
  if(v.screening&&(v.screening<c.days(d1,-10)||v.screening>d1))throw Error('Screening outside ten-day range');
  if(v.screening){
    add('screen','Screening','visit',['screen'],v.screening,{earliest:c.days(d1,-10),latest:d1});
    const list=['Medical history and demographics','Eligibility','Physical examination, height, weight, vitals','Hematology, biochemistry and urinalysis','HIV/hepatitis','Serum pregnancy','Drug-of-abuse and alcohol tests','ECG and ECHO'];
    list.forEach((name,i)=>add('screen.test.'+i,name,'assessment',['assessments','pregtests'],v.screening,{parent:'screen'}));
    const reuse=v.recent_xray!=null&&v.recent_xray>=c.months(d1,-6)&&v.recent_xray<=d1;
    add('screen.xray',reuse?'Use valid previous chest X-ray':'Chest X-ray','assessment',['xray'],v.screening,{parent:'screen',details:{reused:reuse}});
  }else{pending('screen','Enter screening date','visit',['screen']);w.questions.push(question('screening','Enter screening date','date','runtime',['screen','assessments','pregtests','xray']));}
  let stop=null,preg=false;
  for(const event of v.events){
    if(!['withdrawal','pregnancy'].includes(event.type)||!event.at)throw Error('Unknown or undated event');
    const t=c.minutes(event.at,0);if(stop==null||t<stop)stop=t;if(event.type==='pregnancy')preg=true;
  }
  const offsets=[0,5,10,20,25,30,35,45,60,75,90,120,150,180,240,360,480,720,1440,2880];
  function period(n,t,raw) {
    const p='p'+n,day=raw.slice(0,10),check=c.days(day,-1);
    add(p+'.checkin','Day 0 check-in at least twelve hours before dose','visit',['checkin'],null,{latest:c.minutes(t,-720)});
    ['Eligibility recheck','Physical examination and weight','Vitals','Hematology','Urine pregnancy','Drug-of-abuse and alcohol tests'].forEach((name,i)=>
      add(p+'.checkin.test.'+i,name,'assessment',['assessments','pregtests'],check,{parent:p+'.checkin'}));
    if(n===2)add('p2.ecg','ECG before Period II check-in','assessment',['ecg2'],null,{latest:c.minutes(t,-720)});
    add(p+'.dose','Period '+n+' dosing','dose',['dose'],t,{details:{product:n===1?v.sequence[0]:v.sequence[1],mg_per_m2:260,infusion_minutes:30,tolerance_minutes:1}});
    for(let i=0;i<offsets.length;i++){
      const at=c.minutes(t,offsets[i]);
      add(p+'.pk.'+i,i===0?'Pre-infusion PK':'PK '+offsets[i]+' min','assessment',['pk','pk_window'],i===0?null:at,
        {parent:p+'.dose',earliest:i===0?c.minutes(t,-5):at,latest:i===0?t:c.minutes(at,2),details:{sample_ml:4,collection:i===19?'venipuncture':'other arm/sampling cannula'}});
    }
    [15,60,1440,2880].forEach((m,i)=>add(p+'.site.'+i,'Infusion-site monitoring','assessment',['site'],c.minutes(t,m),{parent:p+'.dose'}));
    add(p+'.vital.pre','Pre-dose vital signs','assessment',['vitals'],null,{earliest:c.minutes(t,-60),latest:t,parent:p+'.dose'});
    pending(p+'.vital.half','First post-dose vital: clarify source anchor/window','assessment',['half_vital'],{parent:p+'.dose'});
    [180,360,720,1440,2880].forEach((m,i)=>add(p+'.vital.'+i,'Post-dose vital signs','assessment',['vitals'],c.minutes(t,m),
      {earliest:c.minutes(t,m-30),latest:c.minutes(t,m+30),parent:p+'.dose'}));
    add(p+'.cannula','Remove infusion cannula after infusion; retain sampling access as appropriate','task',['cannula'],null,
      {earliest:c.minutes(t,29),latest:c.minutes(t,46),details:{basis:'29–31 minute infusion endpoint, then within 15 minutes'}});
    if(v.feeding)add(p+'.food',v.feeding==='fasting'?'Fast ten hours before and four after; water restriction one hour either side':'Standard non-high-fat meal; finish within thirty minutes; same meal and relative timing in both periods',
      'preparation',['food'],day,{details:{mode:v.feeding}});
    else{pending(p+'.food','Staff must select fasted/fed plan','preparation',['food']);if(!w.questions.some(q=>q.id==='feeding'))w.questions.push(question('feeding','Select the clinically approved feeding mode','choice','runtime',['food'],['fasting','fed']));}
    const end=c.minutes(t,2880);
    if(n===1)add('p1.checkout.hematology','Hematology at Period I checkout','assessment',['assessments'],end);
    else{
      add('p2.end','End-of-study assessment after the last PK sample','visit',['assessments'],null,{earliest:end});
      add('p2.end.labs','Hematology, chemistry and urinalysis','assessment',['assessments'],null,{earliest:end,parent:'p2.end'});
      add('p2.end.pregnancy','Serum pregnancy','assessment',['pregtests'],null,{earliest:end,parent:'p2.end'});
      add('p2.end.exam','Examination, weight, vitals, ECG and ECHO','assessment',['assessments'],null,{earliest:end,parent:'p2.end'});
    }
  }
  if(stop&&stop<first){add('p1.dose','Withdrawn before dosing','dose',['withdrawal'],first,{status:'cancelled'});}
  else period(1,first,v.first);
  const stopped2=stop!=null&&(second==null||stop<second);
  if(stopped2)add('p2.dose','Period II dosing stopped','dose',['withdrawal'],second,{status:'cancelled'});
  else if(second)period(2,second,v.second);
  else {pending('p2.dose','Second dose date not selected','dose',['gap']);w.questions.push(question('second','Enter the second dose date and time','instant','runtime',['gap']));}
  if(stop)pending('early_assessments','Early-withdrawal assessment package requires clarification','visit',['early_assessments']);
  if(preg)pending('pregnancy.followup','Pregnancy outcome follow-up requires source clarification','task',['preg_follow']);
  let last=null,basis='planned';
  if(stop){
    for(const a of v.actual_doses||[]){if(!a.at)throw Error('Actual dose timestamp missing');const t=c.minutes(a.at,0);if(t>stop)throw Error('Dose recorded after withdrawal');if(last==null||t>last)last=t;}
    basis='actual';
    if(last==null)w.questions.push(question('actual_doses','Record actual administration history before calculating last-dose follow-up','history','runtime',['phone','ae_cutoff']));
  }else last=second;
  if(last&&!preg){
    const call=c.minutes(last,30*1440);add('phone','Telephone safety follow-up','task',['phone'],call,{details:{basis}});
    add('ae.cutoff','Routine AE-recording cutoff','task',['ae_cutoff'],v.next_chemo?c.earliest([call,c.minutes(v.next_chemo,0)]):call);
  }else{
    pending('phone',preg?'Pregnancy follow-up conflict':'Await last-dose facts','task',preg?['preg_follow']:['phone']);
    pending('ae.cutoff','Await last-dose/continuation facts','task',['ae_cutoff']);
  }
  add('restrictions','Medication restrictions retain listed contraceptive, antiemetic and analgesic exceptions and investigator decisions; grapefruit/pomelo and substance restrictions last through stated study intervals','instruction',['restrictions']);
  add('ae.ongoing','Continue existing AE follow-up to resolution/outcome/stabilization/explanation, including after withdrawal','instruction',['ae_ongoing']);
  return {rows:w.rows,questions:w.questions,accounted};
}

// CRD-09 deep review. Arbitrary local helpers and source-linked outputs, no host capabilities.
function schedule(ctx,c) {
 const v=ctx.values,actual={},checkins={},samples={};
 for(const x of v.actual_doses||[]){if(!['p1','p2'].includes(x.key)||!x.at||actual[x.key])throw Error('Invalid actual dose record');actual[x.key]=x;}
 for(const x of v.checkins||[]){if(!['p1','p2'].includes(x.key)||!x.at||checkins[x.key])throw Error('Invalid actual admission');checkins[x.key]=x;}
 for(const x of v.sample_steps||[]){if(!/^p[12]\.pk\.(?:[0-9]|1[0-9])$/.test(x.key)||samples[x.key])throw Error('Invalid/duplicate sample identity');samples[x.key]=x;}
 const stopping=['withdrawal','pregnancy','dose_change_required','study_termination','death'];
 const events=[];let stop=null,dead=false,changed=false;
 for(const x of v.events){if(!x.at||!stopping.includes(x.type)&&x.type!=='sae')throw Error('Unknown or undated source event');
  if(stopping.includes(x.type)){const t=c.minutes(x.at,0);if(stop===null||t<stop)stop=t;events.push({...x,type:x.type==='pregnancy'?'pregnancy':'withdrawal'});}
  if(x.type==='death')dead=true;if(x.type==='dose_change_required')changed=true;}
 const working={...v,first:actual.p1?.at||v.first,second:actual.p2?.at||v.second,events};
 const result=firstPassSchedule({values:working},c),extra=writer(),{add,pending}=extra;
 const explanations={consent:'Recorded consent, never fabricated',eligibility1:'PeriodI PI review',eligibility2:'PeriodII PI review',eligibility_limits:'Strict/inclusive source thresholds',actual_records:'Actual facts retained, deviations labelled',fast_intervals:'Independent fasting/water bounds',fed_match:'Entered meal/finish-to-dose interval',substances:'48-hour restriction',grapefruit:'Ten-day restriction',medication_window:'Fourteen-day restriction',prophylaxis:'Same prophylaxis both periods',continuous_monitor:'Continuous trained-person observation',position:'Supine with medical-event exception',dose_change:'Source requires withdrawal, no dose ladder',clinical_judgment:'Recorded physician decision only',lab_repeat:'One repeat per abnormal-result identity',extra_tests:'Recorded additional orders',wellbeing:'At examinations and vitals',panels:'Explicit AnnexV parameter list',blood_group:'Unspecified visit pending',immunology:'Undefined EOS immunology pending',safety_reporting:'24h from occurrence',safety_detail:'14calendar days',safety_letter:'15days from SAE',ec_death:'30calendar days from death',ec_nondeath:'Malformed anchor pending',centrifuge:'Actual collection+60min',freezer:'Actual centrifuge start+60min',aliquots:'Three labelled cold-chain aliquots',aliquot_volume:'Missing backup allocation pending',shipment:'Receipt-confirmed dependency',reconstitution:'1/5/2/15min minimum steps',storage:'Combined vial/bag24h then ambient4h',dose_formula:'Formula instruction, no clinical rounding',pump:'Actual same-pump check',blood_budget:'Actual known volumes, missing stays unknown',analysis_disposition:'Assay policy separate from care',analysis_missing:'Three consecutive missing draw criterion',analysis_instructions:'Analysis plan instructions, not treatment rules',no_replacement:'Individual dropout versus cohort top-up',archive:'At least15years, no invented start',study_termination:'Logged ending decision'};
 Object.assign(result.accounted,explanations);
 result.accounted.clinical_references='Source ranges, physician decides repeat';result.accounted.contraception_anchor='Lead-in/end-procedure ambiguity pending';
 result.accounted.withdrawal_document='Stop decision and documentation completeness kept separate';
 const first=c.minutes(working.first,0),byKey={};for(const row of result.rows)byKey[row.key]=row;
 function hold(row,rule,input){row.status='pending';row.date=null;row.at=null;row.earliest=null;row.latest=null;row.rules=[rule];row.required_inputs=input?[input]:[];}
 function warn(id,text,details){add(id,text,'instruction',['actual_records'],null,{details:{violation:true,...details}});}
 function ask(id,text,kind,rules,options=[]){if(!extra.questions.some(q=>q.id===id))extra.questions.push(question(id,text,kind,'runtime',rules,options));}
 if(v.consent)add('screen.consent','Recorded informed consent before study admission','task',['consent'],c.minutes(v.consent,0));
 else{pending('screen.consent','Actual consent timestamp required','task',['consent']);ask('consent','Enter actual informed-consent timestamp','instant',['consent']);}
 const labPass={p1:true,p2:true};
 for(const x of v.eligibility_values||[]){if(!['p1','p2'].includes(x.key))throw Error('Unknown eligibility period');
  const tests={anc:n=>n>=1500,platelets:n=>n>=100000,hemoglobin:n=>n>=9,creatinine_uln:n=>n<1.5,ast_uln:n=>n<=2.5,alt_uln:n=>n<=2.5,alp_uln:n=>n<2,bilirubin_uln:n=>n<=1.5};
  for(const name of Object.keys(tests))if(x[name]!=null&&!tests[name](x[name]))labPass[x.key]=false;}
 for(const p of ['p1','p2']){
  const n=p==='p1'?1:2,t=p==='p1'?first:working.second?c.minutes(working.second,0):null;
  const consentGood=Boolean(v.consent),eligible=v.p1_eligible===true&&labPass.p1&&(p==='p1'||v.p2_eligible===true&&labPass.p2);
  const gateRule=!consentGood?'consent':v.p1_eligible!==true?'eligibility1':!labPass.p1||!labPass[p]?'eligibility_limits':'eligibility2';
  const input=!consentGood?'consent':v.p1_eligible!==true?'p1_eligible':gateRule==='eligibility2'?'p2_eligible':null;
  if(v[p+'_eligible']==null&&byKey[p+'.dose']?.status!=='cancelled')ask(p+'_eligible','Record investigator eligibility review for '+p,'boolean',[p==='p1'?'eligibility1':'eligibility2']);
  if(t){
   const ci=checkins[p];
   if(ci){add('record.'+p+'.checkin','Actual admission record','instruction',['actual_records'],c.minutes(ci.at,0));
    if(c.minutes(ci.at,0)>c.minutes(t,-720))warn('deviation.'+p+'.checkin','Recorded check-in is less than12h before dose; do not move the recorded fact',{actual_at:c.minutes(ci.at,0)});
    for(const row of result.rows)if(row.key.startsWith(p+'.checkin.test.'))row.date=ci.at.slice(0,10);
    if(p==='p2'&&byKey['p2.ecg'])byKey['p2.ecg'].latest=c.minutes(ci.at,0);
    if(v.consent&&c.minutes(v.consent,0)>c.minutes(ci.at,0))warn('deviation.'+p+'.consent','Recorded consent is after admission; requires site review',{});
   }
   if(byKey[p+'.checkin'])add(p+'.checkin.demographics','Demographics at Day0 (AnnexureI)','assessment',['panels'],ci?ci.at.slice(0,10):c.days((p==='p1'?working.first:working.second).slice(0,10),-1),{parent:p+'.checkin'});
   if(p==='p2'&&!ci&&byKey['p2.ecg'])hold(byKey['p2.ecg'],'ecg2');
   add(p+'.monitor.continuous','Continuous physician/nurse/trained-person monitoring during infusion','instruction',['continuous_monitor'],null,{details:{from:t,until:actual[p]?.end?c.minutes(actual[p].end,0):null,missing_end:!actual[p]?.end}});
   add(p+'.position','Supine/no movement during infusion; appropriate positioning if a medical event occurs; avoid strenuous activity','instruction',['position']);
   if(v.feeding==='fasting'){
    for(const [key,offset,label] of [['fast.start',-600,'Begin10h predose fast'],['fast.end',240,'Four-hour postdose fast ends'],['water.start',-60,'Begin one-hour predose water restriction'],['water.end',60,'One-hour postdose water restriction ends']])add(p+'.'+key,label,'preparation',['fast_intervals'],c.minutes(t,offset));
   }else if(v.feeding==='fed'){
    if(v.meal_gap_minutes==null||!v.meal_id){pending(p+'.fed.plan','Approved meal identity and meal-finish-to-dose interval required','preparation',['fed_match']);if(!v.meal_id)ask('meal_id','Enter approved standard non-high-fat meal identity','string',['fed_match']);if(v.meal_gap_minutes==null)ask('meal_gap_minutes','Enter approved interval from meal FINISH to dose, in minutes','number',['fed_match']);}
    else add(p+'.fed.plan','Same non-high-fat meal and relative timing both periods; consume within30min','preparation',['fed_match'],null,{earliest:c.minutes(t,-v.meal_gap_minutes-30),latest:c.minutes(t,-v.meal_gap_minutes),details:{meal:v.meal_id,finish_to_dose_minutes:v.meal_gap_minutes}});
   }
   if(actual[p]){add('record.'+p+'.dose','Actual administration record; no inferred completion','instruction',['actual_records'],c.minutes(actual[p].at,0),{details:{end:actual[p].end?c.minutes(actual[p].end,0):null}});
    if(actual[p].end){const end=c.minutes(actual[p].end,0);if(end<t)throw Error('Infusion end precedes start');
     if(end<c.minutes(t,29)||end>c.minutes(t,31))warn('deviation.'+p+'.duration','Recorded infusion duration outside29–31min; retain actual end, request clinical review',{end});
     if(byKey[p+'.cannula']){const row=byKey[p+'.cannula'];row.earliest=end;row.latest=c.minutes(end,15);row.details={basis:'actual infusion completion'};}
    }else if(byKey[p+'.cannula'])hold(byKey[p+'.cannula'],'cannula');
   }else if(byKey[p+'.cannula'])hold(byKey[p+'.cannula'],'cannula');
   const pump=actual[p]?.pump,previous=actual.p1?.pump;
   if(p==='p2'&&pump&&previous){add(p+'.pump','Compare recorded pump to PeriodI','instruction',['pump'],null,{details:{matches:pump===previous,periodI:previous,periodII:pump}});if(pump!==previous)warn('deviation.pump','Different recorded pumps between periods',{});}
   else pending(p+'.pump','Actual patient-specific pump identity needed','instruction',['pump']);
  }
  for(const row of result.rows){const dependent=row.key===p+'.dose'||row.key.startsWith(p+'.pk.')||row.key.startsWith(p+'.site.')||row.key.startsWith(p+'.vital.')||row.key===p+'.cannula';
   if(dependent&&row.status!=='cancelled'&&row.status!=='pending'&&(!consentGood||!eligible))hold(row,gateRule,input);}
 }
 add('restriction.substances','No xanthine/caffeine,tobacco,poppy seeds,alcohol/recreational products48h before first dose and throughout housing','preparation',['substances'],c.minutes(first,-2880));
 add('restriction.grapefruit','No grapefruit/pomelo from10days before first dose through study end','preparation',['grapefruit'],c.minutes(first,-14400));
 add('restriction.medications','Medication restriction14days before dosing and through study; retain protocol exceptions and investigator decision','preparation',['medication_window'],c.minutes(first,-20160));
 const prophylaxis={};for(const x of v.prophylaxis_records||[]){if(!['p1','p2'].includes(x.key)||!x.regimen||prophylaxis[x.key])throw Error('Invalid prophylaxis record');prophylaxis[x.key]=x.regimen;}
 add('prophylaxis.instructions','Antiemetic prophylaxis acceptable only with same prophylaxis both periods; missing records do not establish a match','instruction',['prophylaxis'],null,{details:{requires_matching:true,matches:prophylaxis.p1&&prophylaxis.p2?prophylaxis.p1===prophylaxis.p2:null}});
 if(changed)add('dose.change.instructions','Source requires withdrawal for necessary dose/duration change; do not generate a dose reduction ladder','instruction',['dose_change']);
 if(v.events.some(x=>x.type==='study_termination'))add('study.termination','Logged sponsor/PI/EC termination: stop remaining trial treatment, document reasons and inform participants; do not invent an early-assessment package','instruction',['study_termination']);
 const reasons={};for(const x of v.event_reasons||[]){if(!x.reason||reasons[x.key])throw Error('Missing/duplicate ending reason');reasons[x.key]=x.reason;}
 for(const event of v.events)if(stopping.includes(event.type)){if(reasons[event.key])add('event.'+event.key+'.reason','Recorded reason for ending decision','instruction',['withdrawal_document'],null,{details:{reason:reasons[event.key]}});else{pending('event.'+event.key+'.reason','Record the ending decision reason; treatment stop is already known','instruction',['withdrawal_document']);ask('event_reasons','Record reasons keyed to each ending event','history',['withdrawal_document']);}}
 if(byKey.restrictions)byKey.restrictions.details={medication_review_required:true,exceptions:['spermicidal/barrier contraceptives','antiemetics','analgesics'],interaction_list_non_exhaustive:true};
 for(const row of result.rows){row.details={...row.details,wellbeing:/vital|exam/.test(row.key)||row.key==='screen.test.2'||/checkin\.test\.[12]$/.test(row.key)};}
 const panels={hematology:['Haemoglobin','Absolute WBC counts:neutrophils,lymphocytes,eosinophils,monocytes,basophils','Complete blood counts'],chemistry:['AST','ALT','GGT','ALP','Total bilirubin','Direct bilirubin','Indirect bilirubin','Random blood sugar','Total protein','Albumin','Cholesterol','Triglycerides','Creatinine','eGFR(MDRD)','Urea','Uric acid'],serology:['HIV1&2 antibodies','HBsAg','HCV antibodies'],urine:['Physical examination','Microscopy','Protein','pH','Blood','Urobilinogen','Leucocyte','Glucose','Bilirubin','Ketones','Nitrite','Specific gravity']};
 for(const row of result.rows)if(row.key==='screen.test.3'||row.key==='p2.end.labs')row.details={...row.details,panels:{hematology:panels.hematology,chemistry:panels.chemistry,urine:panels.urine}};
 if(byKey['screen.test.4'])byKey['screen.test.4'].details.panels={serology:panels.serology};
 pending('lab.blood_group','Visit for blood-group assessment is unspecified','assessment',['blood_group']);
 pending('p2.end.immunology','Resolve unspecified EOS immunology panel','assessment',['immunology']);
 add('aliquots.instructions','Three aliquots:unbound,total,backup; label project,patient,period,timepoint,sample,aliquot. Keep below10°C until freezer,store below−20°C,ship on dry ice.','instruction',['aliquots'],null,{details:{count:3}});
 pending('aliquots.backup_volume','Third aliquot volume/allocation requires clarification','task',['aliquot_volume']);
 let knownVolume=0,volumeEntries=0,incompleteVolumes=0;
 for(const x of v.sample_steps||[]){const row=byKey[x.key];
  if(x.at){const at=c.minutes(x.at,0);add('record.sample.'+x.key,'Actual collection fact, retained independently of planned eligibility/cancellation','instruction',['actual_records'],at);if(row){row.details.actual_at=at;if(row.status!=='pending'&&row.status!=='cancelled')row.status='done';const low=row.earliest||row.at,high=row.latest||row.at;if(low&&at<low||high&&at>high)warn('deviation.'+x.key,'Recorded sample is outside its nominal window; use actual collection time for analysis',{actual_at:at});}if(stop&&at>stop)warn('deviation.afterstop.'+x.key,'Actual collection recorded after ending decision; retain fact and request review',{actual_at:at});
   add('sample.'+x.key+'.centrifuge','Start centrifugation within60min of actual collection','task',['centrifuge'],null,{earliest:at,latest:c.minutes(at,60),details:{duration_minutes:10,rpm:3000,temperature:'2–8°C or ambient as specified by validated method'}});
  }else pending('sample.'+x.key+'.centrifuge','Actual collection time required','task',['centrifuge']);
  if(x.centrifuge){const at=c.minutes(x.centrifuge,0);if(x.at&&at<c.minutes(x.at,0))throw Error('Centrifugation precedes collection');add('sample.'+x.key+'.freezer','Place in freezer within60min from actual centrifuge START','task',['freezer'],null,{earliest:at,latest:c.minutes(at,60)});}
  else pending('sample.'+x.key+'.freezer','Actual centrifuge-start time required; never substitute collection time','task',['freezer']);
  if(x.volume!=null||x.discard!=null){if(x.volume!=null&&x.volume<0||x.discard!=null&&x.discard<0)throw Error('Negative blood volume');if(x.volume!=null)knownVolume+=x.volume;if(x.discard!=null)knownVolume+=x.discard;volumeEntries++;if(x.volume==null||x.discard==null)incompleteVolumes++;}
 }
 for(const [p,key] of [['p1','p1.checkout.hematology'],['p2','p2.end']]){const actualLast=samples[p+'.pk.19']?.at;if(actualLast){const at=c.minutes(actualLast,0);if(byKey[key]){if(p==='p1'){byKey[key].at=null;byKey[key].earliest=at;}else for(const row of result.rows)if(row.key==='p2.end'||row.parent==='p2.end')row.earliest=at;}}}
 add('blood.budget','Stated207+5mL limit; known recorded volumes only, missing history is not zero','instruction',['blood_budget'],null,{details:{recorded_ml:volumeEntries&&!incompleteVolumes?knownVolume:null,known_components_ml:volumeEntries?knownVolume:null,incomplete_entries:incompleteVolumes,entries:volumeEntries,stated_limit_ml:212,complete_actual_history:false,exceeded:knownVolume>212?true:null}});
 if(v.aliquot1_received)add('shipment.second','Ship second aliquot set only after confirmed first-set receipt','task',['shipment'],null,{earliest:c.minutes(v.aliquot1_received,0)});else pending('shipment.second','First aliquot-set receipt confirmation required','task',['shipment']);
 if(v.aliquot2_shipped&&(!v.aliquot1_received||c.minutes(v.aliquot2_shipped,0)<c.minutes(v.aliquot1_received,0)))warn('deviation.shipment','Second set shipped without/prior to first-set receipt confirmation',{});
 const repeats={};
 for(const order of v.clinical_orders||[]){if(!['vital_repeat','lab_repeat','extra_lab','extra_ecg'].includes(order.kind))throw Error('Unknown order kind');const rule=order.kind==='vital_repeat'?'clinical_judgment':order.kind==='lab_repeat'?'lab_repeat':'extra_tests';
  let allowed=order.approved===true;
  if(order.kind==='lab_repeat'){if(!order.result)allowed=false;else{repeats[order.result]=(repeats[order.result]||0)+1;if(repeats[order.result]>1)allowed=false;}}
  if(allowed)add('order.'+order.key,'Recorded investigator order; staff performs assessment','instruction',[rule],order.at?c.minutes(order.at,0):null,{details:{assessment:order.kind}});else pending('order.'+order.key,'Investigator authorization or allowed one-repeat limit not satisfied','instruction',[rule]);}
 for(const x of v.preparations||[]){const p='prep.'+x.key;
  if(x.injection_start)add(p+'.inject','Slow diluent injection minimum1min','instruction',['reconstitution'],null,{earliest:c.minutes(x.injection_start,1)});
  if(x.injection_end)add(p+'.wet','Minimum5min wetting after injection complete','instruction',['reconstitution'],null,{earliest:c.minutes(x.injection_end,5)});
  if(x.wet_end)add(p+'.swirl','Minimum2min gentle swirl after wetting','instruction',['reconstitution'],null,{earliest:c.minutes(x.wet_end,2)});
  if(x.foam===true){if(x.swirl_end)add(p+'.foam','Stand at least15min and until foam subsides; staff confirms appearance','instruction',['reconstitution'],null,{earliest:c.minutes(x.swirl_end,15)});else pending(p+'.foam','Actual start of foam-standing interval required','instruction',['reconstitution']);}
  if(x.reconstituted)add(p+'.fridge','Combined vial+bag refrigerated storage≤24h; do not reset clock on bag transfer','instruction',['storage'],null,{latest:c.minutes(x.reconstituted,1440)});
  if(x.ambient)add(p+'.ambient','Ambient bag storage≤4h after combined refrigeration','instruction',['storage'],null,{latest:c.minutes(x.ambient,240)});
 }
 add('dose.formula.instructions','Use DuBois BSA=0.007184×weight(kg)^0.425×height(cm)^0.725; dose=260×BSA; volume=dose/5. Do not invent rounding, eligibility or a prescribing decision.','instruction',['dose_formula']);
 for(const x of v.body_sizes||[]){if(!['p1','p2'].includes(x.key))throw Error('Unknown body-size period');if(x.height_cm==null||x.weight_kg==null)pending('calculation.'+x.key,'Actual height and weight needed for calculation','instruction',['dose_formula']);else{if(x.height_cm<=0||x.weight_kg<=0)throw Error('Positive height/weight required');const bsa=0.007184*Math.pow(x.weight_kg,.425)*Math.pow(x.height_cm,.725);add('calculation.'+x.key,'Mathematical candidate only; no dose rounding/order is authorized','instruction',['dose_formula'],null,{details:{unrounded_bsa_m2:bsa,unrounded_dose_mg:260*bsa,unrounded_volume_ml:52*bsa,display_bsa_m2:bsa.toFixed(6),clinical_order_required:true}});}}
 for(const event of v.events)if(['sae','death'].includes(event.type)||(event.type==='pregnancy'&&(actual.p1||actual.p2))){const id='report.'+event.key,at=c.minutes(event.at,0),date=event.at.slice(0,10);
  add(id+'.initial','Initial source-protocol SAE/pregnancy notification within24h; no messages sent','task',['safety_reporting'],null,{latest:c.minutes(at,1440)});
  for(const role of ['investigator','sponsor'])add(id+'.'+role,'Detailed '+role+' source-protocol report within14calendar days','task',['safety_detail'],null,{latest:c.days(date,14)});
  add(id+'.letter','CRO physician source-protocol safety letter to other investigators','task',['safety_letter'],null,{latest:c.days(date,15)});
  if(event.type==='death')add(id+'.ec','EC source-protocol death report','task',['ec_death'],null,{latest:c.days(date,30)});else pending(id+'.ec','Resolve malformed nonfatal EC reporting anchor','task',['ec_nondeath']);}
 if(v.withdrawal_reason)add('analysis.disposition','Sample analysis disposition, independent of treatment/safety follow-up','instruction',['analysis_disposition'],null,{details:{assay:v.withdrawal_reason==='adverse_event'?'safety_only':'do_not_assay'}});
 for(const p of [1,2]){const indices=[];for(const x of v.missing_draws||[]){if(![1,2].includes(x.period)||!Number.isInteger(x.index)||x.index<0||x.index>19)throw Error('Invalid missing-draw record');if(x.period===p)indices.push(x.index);}let run=0,max=0;for(let i=0;i<20;i++){run=indices.includes(i)?run+1:0;max=Math.max(max,run);}if(indices.length)add('analysis.p'+p,'PK/statistical evaluation exclusion criterion only; never automatic treatment withdrawal','instruction',['analysis_missing'],null,{details:{excluded:max>=3,longest_missing_run:max}});}
 add('analysis.instructions','Use actual collection times; belowLOQ→zero; missing remains missing. Exclude predose>5%Cmax or fewer than5consecutive nonzero postdose concentrations. Delegate terminal-phase estimation,ANOVA,outlier paired analyses and study-stage decisions to validated analysis/SAP. Do not modify patient care from analysis exclusions.','instruction',['analysis_instructions']);
 add('recruitment.instructions','Do not replace an individual post-dose dropout; cohort enrollment/top-up and two-stage decisions are separate investigator/SAP processes. Analysts remain blinded through analysis.','instruction',['no_replacement']);
 add('archive.instructions','Archive raw data,protocol,signed consent and final report for at least15years; actual archival start/authority needed for any disposal date','instruction',['archive'],null,{details:{minimum_years:15}});
 add('clinical.references','Source vital-reference ranges; abnormal values do not automatically select repeat assessment or withdrawal','instruction',['clinical_references'],null,{details:{systolic:{low:100,high:140,unit:'mmHg'},diastolic:{low:60,high:90,unit:'mmHg'},pulse:{low:50,high:100,unit:'per minute'},temperature:{low:95,high:100,unit:'F'},respiratory:{low:12,high:20,unit:'breaths per minute'}}});
 add('physical.instructions','Physical examination:general appearance,skin,neck/thyroid,eyes,ears,nose,throat,lungs,heart,abdomen,back,lymph nodes,extremities,basic nervous system. Record ECG/ECHO identifiers,date/actual time and signed interpretation.','instruction',['wellbeing']);
 pending('contraception.plan','Resolve30-day lead-in and last-study-procedure anchor before assigning contraception dates; preserve source sterile≥6months/postmenopausal≥1year alternatives','instruction',['contraception_anchor']);
 if(actual.p2&&byKey.phone&&byKey.phone.status!=='pending')byKey.phone.details.basis='actual';
 // Cancellation is based on known occurrence/earliest time; already recorded facts and site tasks remain.
 if(stop)for(const row of [...result.rows,...extra.rows]){if(row.status==='pending'||row.status==='cancelled'||row.status==='done'||row.category==='instruction'||row.key==='phone'||row.key==='ae.cutoff'||row.key.endsWith('.cannula')||row.key.startsWith('report.')||row.key.startsWith('sample.')||row.key.startsWith('shipment.'))continue;const time=row.at||row.earliest;const future=time?time>stop:row.date?row.date>stop.slice(0,10):false;const afterReceivedDose=row.category==='preparation'&&row.key.startsWith('p1.')&&actual.p1&&c.minutes(actual.p1.at,0)<=stop;if(future&&!afterReceivedDose)row.status='cancelled';}
 if(dead&&byKey.phone&&byKey.phone.status!=='pending')byKey.phone.status='cancelled';
 result.rows.push(...extra.rows);result.questions.push(...extra.questions);
 return result;
}
