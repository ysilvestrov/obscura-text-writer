// #408 (WAITLIST-001-S15): the price test of the Paid version page. Each page load shows one of two planned
// prices, picked by one random bit, and writes it into the hidden `variant` field, so the waitlist row records
// the price that was on screen when the form was sent. The link label (utm_source) goes into `source`.
// Nothing is kept on the device (no cookies, no storage) and nothing is sent except the form itself.
// Without the script, or without crypto.getRandomValues, the page says the price will be announced.
(function(){
  function pick(byte){return byte&1?'high':'low'}

  function setup(doc,loc,cryptoObj){
    var none=doc.querySelector('[data-price-none]');
    var blocks={low:doc.querySelector('[data-price-variant="low"]'),high:doc.querySelector('[data-price-variant="high"]')};
    var variantField=doc.querySelector('input[name="variant"]'),sourceField=doc.querySelector('input[name="source"]');
    if(!none||!blocks.low||!blocks.high)return null;
    // Back from the Worker after signing up: a new draw would show the other price, so show none.
    if(loc.hash==='#waitlist-ok'){none.hidden=true;blocks.low.hidden=true;blocks.high.hidden=true;return null}
    if(!cryptoObj||typeof cryptoObj.getRandomValues!=='function')return null;
    var variant=pick(cryptoObj.getRandomValues(new Uint8Array(1))[0]);
    none.hidden=true;blocks.low.hidden=variant!=='low';blocks.high.hidden=variant!=='high';
    if(variantField)variantField.value=variant;
    if(sourceField)sourceField.value=(new URLSearchParams(loc.search||'').get('utm_source')||'').slice(0,32);
    return variant;
  }

  if(typeof module!=='undefined'&&module.exports)module.exports={pick:pick,setup:setup};
  else setup(document,location,window.crypto);
})();
