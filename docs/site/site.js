// Language choice of the user-guide site (DOCS-SITE-S09). Ukrainian pages are the root, so a visitor
// whose browser lists no Ukrainian goes to the same page in English. A language picked with the
// switcher is remembered and wins over the browser (a remembered English also leaves Ukrainian pages). Crawlers stay put: hreflang links tell them about
// the other language. Storage may be unavailable (private mode, blocked cookies): then nothing is
// remembered and the browser languages decide.
(function(){
  var KEY='obscura.site.lang';
  var BOTS=/bot|crawl|spider|slurp|facebookexternalhit|preview/i;
  function read(){try{return window.localStorage.getItem(KEY)}catch(e){return null}}
  function write(lang){try{window.localStorage.setItem(KEY,lang)}catch(e){}}
  function speaksUkrainian(languages){
    for(var i=0;i<languages.length;i++)if(/^uk(-|$)/i.test(languages[i]||''))return true;
    return false;
  }
  var root=document.documentElement;
  var alt=root.getAttribute('data-alt');
  if(root.lang==='uk'&&alt){
    var stored=read();
    var languages=navigator.languages&&navigator.languages.length?navigator.languages:[navigator.language||''];
    var leave=stored==='en'||(stored!=='uk'&&!BOTS.test(navigator.userAgent||'')&&!speaksUkrainian(languages));
    // The query (utm_* of an ad) goes along; the hash does not, since section ids differ between languages.
    if(leave){window.location.replace(alt+(window.location.search||''));return}
  }
  // A switch by hand keeps the query too (utm_source of a post or of the Store app, WAITLIST-001), so the
  // waitlist form on the other language still counts the channel; the hash stays behind, as above. The href
  // itself carries it, so "open in a new tab" keeps it as well.
  function carry(link){
    var href=link.getAttribute('href')||'';
    if(window.location.search&&href.indexOf('?')<0)link.setAttribute('href',href+window.location.search);
  }
  // Ghost Rewrite (rewrite.obscurawriter.com) leads to the home page, and the form is on the paid page: its label, and
  // no other, goes along with the link, so the count of the other channels stays as it was (WAITLIST-001).
  function passRewrite(links){
    if(!/[?&]utm_source=rewrite(&|$)/.test(window.location.search||''))return;
    for(var i=0;i<links.length;i++){
      var href=/^((?:\.\.\/)?paid\.html)(#.*)?$/.exec(links[i].getAttribute('href')||'');
      if(href)links[i].setAttribute('href',href[1]+'?utm_source=rewrite'+(href[2]||''));
    }
  }
  document.addEventListener('DOMContentLoaded',function(){
    var links=document.querySelectorAll('a[data-lang]');
    for(var i=0;i<links.length;i++)carry(links[i]);
    passRewrite(document.querySelectorAll('a[href]'));
  });
  document.addEventListener('click',function(event){
    var link=event.target&&event.target.closest?event.target.closest('a[data-lang]'):null;
    if(link)write(link.getAttribute('data-lang'));
  });
})();
