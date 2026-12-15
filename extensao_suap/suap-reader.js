(() => {
  if (window.__ORCA_SUAP_READER__) return;
  window.__ORCA_SUAP_READER__ = true;
  const clean = s => String(s || '').replace(/\s+/g,' ').trim();
  const text = clean(document.body?.innerText || '');
  const numeroMatch = text.match(/\b\d{5}\.\d{6}\.\d{4}-\d{2}\b/);
  const rows = [...document.querySelectorAll('table tr')].map(tr => [...tr.querySelectorAll('th,td')].map(c=>clean(c.innerText)).filter(Boolean)).filter(r=>r.length);
  const metadados = {};
  document.querySelectorAll('dl').forEach(dl => {
    const children=[...dl.children];
    for(let i=0;i<children.length-1;i++) if(children[i].tagName==='DT') metadados[clean(children[i].innerText)] = clean(children[i+1].innerText);
  });
  rows.forEach(r=>{if(r.length===2)metadados[r[0]]=r[1]});
  const links=[...document.querySelectorAll('a[href]')].map(a=>({texto:clean(a.innerText||a.title),url:new URL(a.getAttribute('href'),location.href).href}));
  const documentos=links.filter(x=>/documento|arquivo|pdf|visualizar|baixar|download/i.test(x.texto+' '+x.url));
  const pick=(patterns)=>{const key=Object.keys(metadados).find(k=>patterns.some(p=>p.test(k)));return key?metadados[key]:''};
  const assunto=pick([/assunto/i,/especifica[cç][aã]o/i,/descri[cç][aã]o/i]);
  const interessado=pick([/interessad/i]);
  const setor=pick([/setor atual/i,/localiza[cç][aã]o/i,/setor/i]);
  const situacao=pick([/situa[cç][aã]o/i,/status/i]);
  const processo={numero:numeroMatch?.[0]||'',assunto,interessado,setor,situacao,titulo:clean(document.title),id:(location.pathname.match(/\/(\d+)\/?$/)||[])[1]||''};
  const payload={ok:true,url:location.href,processo,metadados,documentos, tabelas:rows, texto:text.slice(0,30000)};
  chrome.runtime.sendMessage({type:'ORCA_SUAP_DOM_EXTRACTED',payload});
})();
