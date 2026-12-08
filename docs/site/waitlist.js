// #408 (WAITLIST-001-S18): the waitlist form of the Paid version page. When the form is sent, the link label
// (utm_source of the page address) goes into the hidden `source` field, so the Worker can count signups per
// channel. The label is read only at that moment: nothing is kept on the device and nothing else is sent.
(function(){
  function label(search){return (new URLSearchParams(search||'').get('utm_source')||'').slice(0,32)}

  function setup(doc,loc){
    var form=doc.querySelector('form.waitlist-form');
    var field=form?form.querySelector('input[name="source"]'):null;
    if(!form||!field)return false;
    form.addEventListener('submit',function(){field.value=label(loc.search)});
    return true;
  }

  if(typeof module!=='undefined'&&module.exports)module.exports={label:label,setup:setup};
  else setup(document,location);
})();
