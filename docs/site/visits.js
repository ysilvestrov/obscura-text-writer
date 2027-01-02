// WAITLIST-001-S24: counts opens of the home page and of the Paid version page, and of its form, by link label.
// It sends the step, the page language and the label; no cookie, no identifier. `?visits=off` turns the count off
// in this browser (the only thing kept on the device), `?visits=on` turns it back on.
(function(){
  var KEY='obscura.site.visits';
  var BOTS=/bot|crawl|spider|slurp|facebookexternalhit|preview/i; // the same list as in site.js
  var RESULT=/^#waitlist-(ok|invalid|captcha|error)$/;
  var STEPS=[];for(var i=0;i<=100;i++)STEPS.push(i/100);

  function isOff(win){
    var choice=new URLSearchParams(win.location.search||'').get('visits');
    try{
      if(choice==='off')win.localStorage.setItem(KEY,'off');
      if(choice==='on')win.localStorage.removeItem(KEY);
      return win.localStorage.getItem(KEY)==='off';
    }catch(e){return choice==='off'}
  }

  function pagePath(path){return path.replace(/\/$/,'/index.html')}

  // The label of the link; without one, "site" for a visitor from another page of this site. The same page in the
  // other language does not count as another page: site.js itself sends visitors there.
  function label(doc,loc){
    var raw=(new URLSearchParams(loc.search||'').get('utm_source')||'').trim().toLowerCase();
    if(raw)return /^[a-z0-9_-]{1,32}$/.test(raw)?raw:'other';
    try{
      var from=new URL(doc.referrer);
      if(from.origin!==loc.origin)return '';
      var alt=doc.documentElement.getAttribute('data-alt');
      return alt&&pagePath(new URL(alt,loc.href).pathname)===pagePath(from.pathname)?'':'site';
    }catch(e){return ''}
  }

  function setup(win,endpoint,step){
    var doc=win.document,loc=win.location,off=isOff(win),source=label(doc,loc),back=RESULT.test(loc.hash||'');
    var form=doc.querySelector('form.waitlist-form'),widget=doc.querySelector('.cf-turnstile');
    // A value Turnstile does not allow breaks its widget, so only these fixed words and a clean label get here.
    if(widget)widget.setAttribute('data-action',off?'off':back?'return':source||'none');
    if(off&&form){
      var field=doc.createElement('input');
      field.type='hidden';field.name='visits';field.value='off';
      form.appendChild(field);
    }
    if(off||back||win.navigator.webdriver||BOTS.test(win.navigator.userAgent||''))return;

    function send(name){
      try{
        win.fetch(endpoint,{method:'POST',mode:'no-cors',credentials:'omit',keepalive:true,
          body:new URLSearchParams({step:name,lang:doc.documentElement.lang,source:source})}).catch(function(){});
      }catch(e){}
    }
    function start(){
      send(step);
      if(!form||!win.IntersectionObserver)return;
      // Half of the form, or half of the window when the form is taller than it. The browser reports only at the
      // steps, so one step short of the half is enough: a visitor who stops exactly at the half is still counted.
      var observer=new win.IntersectionObserver(function(entries){
        for(var i=0;i<entries.length;i++){
          var entry=entries[i],room=entry.rootBounds?entry.rootBounds.height:win.innerHeight;
          var height=entry.boundingClientRect.height;
          if(entry.isIntersecting&&entry.intersectionRect.height+height/100>=Math.min(height,room)/2){
            observer.disconnect();send('form');return;
          }
        }
      },{threshold:STEPS});
      observer.observe(form);
    }
    if(doc.prerendering)doc.addEventListener('prerenderingchange',start,{once:true});
    else start();
  }

  if(typeof module!=='undefined'&&module.exports)module.exports={setup:setup};
  else setup(window,document.currentScript.getAttribute('data-endpoint'),document.currentScript.getAttribute('data-step'));
})();
