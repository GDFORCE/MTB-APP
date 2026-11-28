function schedule(ctx,c){const v=ctx.values,w=writer(),{add,pending}=w;
 const accounted={consent:'Before study procedures',postop:'Actual surgery anchor',follow:'Calendar anniversaries',mode:'Attendance exception',common:'Supplied common end',tests:'Prior optional election',creatinine:'One year and final',duration:'Conflict pending'};
 if(v.end&&v.end<v.surgery)throw Error('End precedes surgery');
 pending('baseline','Consent and baseline before randomization/surgery','visit',['consent']);
 for(const n of [1,2])add('d'+n,'Postoperative CKMB','assessment',['postop'],c.days(v.surgery,n));
 function visit(id,t,mode,battery,renal){add(id,id+' follow-up','visit',['follow','mode',...(v.end?['common']:[])],t,{details:{mode}});if(v.battery&&battery)add(id+'.battery','EuroQoL, MoCA, Trail Making and DSST','assessment',['tests'],t,{parent:id});if(renal)add(id+'.creatinine','Creatinine','assessment',['creatinine'],t,{parent:id});}
 visit('discharge',v.discharge||null,'clinic',true,false);
 visit('d30',c.days(v.surgery,30),v.remote?'telephone':'clinic',true,false);
 visit('m6',c.months(v.surgery,6),'telephone',false,false);
 const year1=c.months(v.surgery,12);if(!v.end||year1<v.end)visit('y1',year1,v.remote?'telephone':'clinic',true,true);
 if(v.end){for(let n=2;;n++){const t=c.months(v.surgery,12*n);if(t>=v.end)break;visit('y'+n,t,'telephone',false,false);}visit('final',v.end,v.remote?'telephone':'clinic',true,true);}
 else{pending('final','Common study end date required','visit',['common']);w.questions.push(question('end','Enter the approved common study end date','date','site',['common']));}
 return{rows:w.rows,questions:w.questions,accounted};}
