// Generic output helpers, not a clinical scheduling vocabulary or a second engine.
function writer() {
  const rows=[],questions=[];
  function add(key,label,category,rules,time=null,extra={}) {
    const isTime=typeof time==='string'&&time.includes('T');
    rows.push({key,label,category,rules,explanation:label,...(isTime?{at:time}:{date:time}),...extra});
  }
  function pending(key,label,category,rules,extra={}) {add(key,label,category,rules,null,{status:'pending',...extra});}
  return {rows,questions,add,pending};
}
function question(id,text,kind,scope,rules,options=[]) {return {id,text,kind,scope,rules,options};}
