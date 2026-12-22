function mImp(v){return new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(Number(v||0))}
function eImp(v){return String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function dataBR(v){const m=/^(\d{2})\/(\d{2})\/(\d{4})$/.exec(v||'');if(!m)return false;const d=new Date(+m[3],+m[2]-1,+m[1]);return d.getFullYear()===+m[3]&&d.getMonth()===+m[2]-1&&d.getDate()===+m[1]}
function isoBR(v){const m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(v||'');return m?`${m[3]}/${m[2]}/${m[1]}`:''}
function brISO(v){const m=/^(\d{2})\/(\d{2})\/(\d{4})$/.exec(v||'');return m?`${m[3]}-${m[2]}-${m[1]}`:''}
function mascaraImp(id){const x=document.getElementById(id);x.addEventListener('input',()=>{let v=x.value.replace(/\D/g,'').slice(0,8);if(v.length>4)v=v.slice(0,2)+'/'+v.slice(2,4)+'/'+v.slice(4);else if(v.length>2)v=v.slice(0,2)+'/'+v.slice(2);x.value=v})}
function abrirCalendarioImp(id){const p=document.getElementById(id+'Picker'),x=document.getElementById(id);p.value=brISO(x.value);if(p.showPicker)p.showPicker();else p.click()}
function barraImp(p){return `<div class="progress-area"><div class="progress-head"><strong>Importação em andamento</strong><span>${p}%</span></div><div class="progress-track"><div class="progress-bar" style="width:${p}%"></div></div></div>`}
function impParams(){const campus=document.getElementById('impCampus').value,inicio=document.getElementById('impInicio').value,fim=document.getElementById('impFim').value;if(!dataBR(inicio)||!dataBR(fim))throw Error('Informe as datas no formato DD/MM/AAAA.');return {campus,inicio,fim}}
function impStatus(html){document.getElementById('impStatus').innerHTML=html}
async function acompanharImp(id){while(true){await new Promise(r=>setTimeout(r,800));const r=await fetch('/api/importacao/status/'+id),d=await r.json();if(!r.ok){impStatus(`<strong class="error">Erro:</strong> ${eImp(d.erro)}`);return}impStatus(`${barraImp(Number(d.progresso||0))}<p><strong>${eImp(d.campus)}</strong> · ${eImp(d.inicio)} a ${eImp(d.fim)}</p><p>${eImp(d.mensagem||'')}</p><p><strong>Data:</strong> ${eImp(d.data_atual||'—')} · <strong>Fase:</strong> ${eImp(d.fase||'—')} · <strong>Documentos:</strong> ${d.documentos||0} · <strong>Impactos:</strong> ${d.impactos||0}</p>`);if(d.status==='concluida'){impStatus(`${barraImp(100)}<h3>Importação concluída</h3><p>${d.documentos||0} documentos · ${d.impactos||0} impactos.</p>`);carregarAuditoriaImp();return}if(d.status==='erro'){impStatus(`<h3>Importação interrompida</h3><p class="error">${eImp(d.erro||d.mensagem)}</p><p>Os dados já confirmados permanecem salvos.</p>`);carregarAuditoriaImp();return}}}
async function iniciarImportacaoImp(fase=null){try{const p=impParams(),forcar=document.getElementById('impForcar').checked?1:0;const nomes={1:'Empenhos',2:'Liquidações',3:'Pagamentos'},alvo=fase?`Reprocessar ${nomes[fase]}`:'Importar período completo';if(!confirm(`${alvo} de ${p.inicio} a ${p.fim}?`))return;document.querySelectorAll('.phase-btn,.importar-btn').forEach(b=>b.disabled=true);impStatus(`${barraImp(0)}<p>Iniciando...</p>`);let u=`/importar?campus=${encodeURIComponent(p.campus)}&inicio=${encodeURIComponent(p.inicio)}&fim=${encodeURIComponent(p.fim)}&forcar=${forcar}`;if(fase)u+=`&fase=${fase}`;const r=await fetch(u),d=await r.json();if(!r.ok)throw Error(d.erro);await acompanharImp(d.job_id)}catch(e){impStatus(`<strong class="error">Erro:</strong> ${eImp(e.message)}`)}finally{document.querySelectorAll('.phase-btn,.importar-btn').forEach(b=>b.disabled=false)}}
async function validarPortalImp(){try{const p=impParams();document.getElementById('impValidacao').innerHTML='<p>Consultando fechamento do Portal...</p>';const r=await fetch(`/api/validacao-portal?campus=${encodeURIComponent(p.campus)}&inicio=${encodeURIComponent(p.inicio)}&fim=${encodeURIComponent(p.fim)}`),d=await r.json();if(!r.ok)throw Error(d.erro||'Erro');const rows=(d.meses||[]).map(x=>`<tr><td>${eImp(x.mes)}</td><td>${mImp(x.portal.empenhado)}</td><td>${mImp(x.portal.liquidado)}</td><td>${mImp(x.portal.pago_2026)}</td><td>${mImp(x.portal.rp_pago)}</td><td>${eImp(x.modo||'dados_abertos')}</td></tr>`).join('');document.getElementById('impValidacao').innerHTML=`<p><strong>Fonte:</strong> ${eImp(d.modo)} · ${eImp(d.consultado_em||'')}</p><div class="table-wrapper"><table class="audit-table"><thead><tr><th>Mês</th><th>Empenhado</th><th>Liquidado</th><th>Pago</th><th>RP Pago</th><th>Fonte</th></tr></thead><tbody>${rows}</tbody></table></div>`;carregarAuditoriaImp()}catch(e){document.getElementById('impValidacao').innerHTML=`<p class="error">${eImp(e.message)}</p>`}}
async function auditarPeriodoImp(){try{const p=impParams();document.getElementById('impValidacao').innerHTML='<p>Executando auditoria somente leitura...</p>';const r=await fetch(`/api/auditoria-periodo?campus=${encodeURIComponent(p.campus)}&inicio=${encodeURIComponent(p.inicio)}&fim=${encodeURIComponent(p.fim)}`),d=await r.json();if(!r.ok)throw Error(d.erro||'Erro');document.getElementById('impValidacao').innerHTML=`<p><strong>Auditoria concluída:</strong> ${eImp(d.inicio)} a ${eImp(d.fim)} · ${d.dias?.length||0} dia(s) analisado(s).</p><pre>${eImp(JSON.stringify(d,null,2))}</pre>`}catch(e){document.getElementById('impValidacao').innerHTML=`<p class="error">${eImp(e.message)}</p>`}}
async function carregarAuditoriaImp(){const campus=document.getElementById('impCampus').value;try{const r=await fetch('/api/auditoria?campus='+encodeURIComponent(campus)),d=await r.json();if(!r.ok)throw Error(d.erro);document.getElementById('audCards').innerHTML=`<div class="metric"><span>Importações</span><strong>${d.resumo.importacoes}</strong></div><div class="metric"><span>Divergências pendentes</span><strong>${d.resumo.divergencias_pendentes}</strong></div><div class="metric"><span>Divergências verificadas</span><strong>${d.resumo.divergencias_verificadas}</strong></div><div class="metric"><span>Campus</span><strong>${eImp(d.campus)}</strong></div>`;document.getElementById('audImportacoes').innerHTML=d.importacoes.length?d.importacoes.map(x=>`<tr><td>${eImp(x.criado_em)}</td><td>${eImp(x.inicio)} a ${eImp(x.fim)}</td><td>${eImp(x.status)}</td><td>${x.documentos}</td><td>${x.impactos}</td><td>${eImp(x.erro||'—')}</td></tr>`).join(''):'<tr><td colspan="6">Nenhuma importação registrada.</td></tr>';document.getElementById('audDivergencias').innerHTML=d.divergencias.length?d.divergencias.map(x=>`<tr><td>${eImp(x.mes)}</td><td>${eImp(x.consultado_em)}</td><td>${mImp(x.dif.empenhado)}</td><td>${mImp(x.dif.liquidado)}</td><td>${mImp(x.dif.pago)}</td><td>${mImp(x.dif.rp)}</td><td><span class="status-badge ${x.status==='VERIFICADA'?'ok':'warn'}">${eImp(x.status)}</span></td><td><button class="button secondary small" onclick="abrirAudImp(${x.id},'${eImp(x.status)}','${eImp(x.observacao)}')">Verificar</button></td></tr>`).join(''):'<tr><td colspan="8">Nenhuma divergência registrada.</td></tr>'}catch(e){document.getElementById('audDivergencias').innerHTML=`<tr><td colspan="8" class="error">${eImp(e.message)}</td></tr>`}}
function abrirAudImp(id,status,obs){document.getElementById('audId').value=id;document.getElementById('audStatus').value=status;document.getElementById('audObs').value=obs||'';document.getElementById('audModal').classList.remove('hidden')}
function fecharAudImp(){document.getElementById('audModal').classList.add('hidden')}
async function salvarAudImp(){const id=document.getElementById('audId').value;const r=await fetch('/api/auditoria/divergencia/'+id+'/status',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({status:document.getElementById('audStatus').value,observacao:document.getElementById('audObs').value})});const d=await r.json();if(!r.ok){alert(d.erro||'Erro');return}fecharAudImp();carregarAuditoriaImp()}
document.addEventListener('DOMContentLoaded',()=>{mascaraImp('impInicio');mascaraImp('impFim');['impInicio','impFim'].forEach(id=>document.getElementById(id+'Picker').addEventListener('change',e=>{if(e.target.value)document.getElementById(id).value=isoBR(e.target.value)}));document.getElementById('impCampus').addEventListener('change',carregarAuditoriaImp);
 const btnTodos=document.getElementById('btnImportarTodos');
 if(btnTodos) btnTodos.addEventListener('click',()=>window.iniciarImportacaoTodos());document.getElementById('audModal').addEventListener('click',e=>{if(e.target.id==='audModal')fecharAudImp()});carregarAuditoriaImp()})


window.iniciarImportacaoTodos = async function(){
 const inicio=document.getElementById('impInicio')?.value;
 const fim=document.getElementById('impFim')?.value;
 const fase=document.querySelector('input[name="impTodosFase"]:checked')?.value || 'todas';
 const box=document.getElementById('impTodosResultado');
 const b=document.getElementById('btnImportarTodos');
 let cronometro=null;
 if(!box||!b){alert('Não foi possível localizar o painel de importação. Atualize a página.');return}
 if(!dataBR(inicio)||!dataBR(fim)){box.innerHTML='<p class="error">Informe datas válidas nos campos Data inicial e Data final.</p>';return}
 if(!confirm(`Importar ${fase==='todas'?'todas as fases':fase} de todos os campi, de ${inicio} a ${fim}? Os dados existentes serão preservados.`))return;
 b.disabled=true;
 box.innerHTML=`<div class="progress-area"><div class="progress-head"><strong>Solicitando início da importação...</strong><span>0%</span></div><div class="progress-track"><div class="progress-bar" style="width:0%"></div></div></div><p>Conectando ao servidor...</p>`;
 try{
  const u=`/importar-todos?inicio=${encodeURIComponent(inicio)}&fim=${encodeURIComponent(fim)}&fase=${encodeURIComponent(fase)}`;
  const r=await fetch(u,{method:'GET',headers:{'Accept':'application/json'},cache:'no-store'});
  const raw=await r.text(); let d; try{d=JSON.parse(raw)}catch(_){throw Error(`Servidor respondeu HTTP ${r.status} sem JSON. Verifique se a sessão expirou ou consulte o log do ORÇA+.`)}
  if(!r.ok)throw Error(d.erro||`Falha ao iniciar (HTTP ${r.status})`);
  if(!d.job_id)throw Error('O servidor não retornou o identificador da importação.');
  box.innerHTML=`<div class="progress-area"><div class="progress-head"><strong>Importação iniciada</strong><span>0%</span></div><div class="progress-track"><div class="progress-bar" style="width:0%"></div></div></div><p>${d.campi||0} campi na fila. Acompanhe abaixo o andamento por campus.</p><div id="impTodosDetalhe"></div>`;
  let falhasStatus=0, ultimoAvanco=Date.now(), ultimoEstado=null;
  cronometro=setInterval(()=>{
   const el=document.getElementById('impTodosAtividade');
   if(el){const s=Math.max(0,Math.floor((Date.now()-ultimoAvanco)/1000));el.textContent=s<60?`Atualização há ${s}s`:`Sem nova atualização há ${Math.floor(s/60)}min ${s%60}s`;}
  },1000);
  while(true){
   await new Promise(resolve=>setTimeout(resolve,1000));
   let sr, stRaw, st;
   try {
    sr=await fetch(`/api/importacao/status/${encodeURIComponent(d.job_id)}`,{headers:{'Accept':'application/json'},cache:'no-store'});
    stRaw=await sr.text();
    try{st=JSON.parse(stRaw)}catch(_){
     if([502,503,504,429].includes(sr.status)) throw Object.assign(new Error(`Portal/servidor temporariamente indisponível (HTTP ${sr.status})`),{transitorio:true});
     throw Error(`Não foi possível ler o andamento (HTTP ${sr.status}). ${stRaw.slice(0,160)}`);
    }
    if(!sr.ok){
     if([502,503,504,429].includes(sr.status)) throw Object.assign(new Error(st.erro||`Servidor temporariamente indisponível (HTTP ${sr.status})`),{transitorio:true});
     throw Error(st.erro||`Falha ao consultar andamento (HTTP ${sr.status})`);
    }
    falhasStatus=0;
   }catch(erroConsulta){
    falhasStatus++;
    if(falhasStatus>60) throw Error(`A conexão com o painel não foi restabelecida após 60 tentativas. A importação pode continuar no servidor; não inicie outra antes de conferir o resultado. Último erro: ${erroConsulta.message}`);
    const espera=Math.min(10000,1000*Math.ceil(falhasStatus/2));
    const detalheAtual=document.getElementById('impTodosDetalhe');
    if(detalheAtual){let aviso=detalheAtual.querySelector('.imp-reconectando');if(!aviso){aviso=document.createElement('p');aviso.className='imp-reconectando note';detalheAtual.prepend(aviso)}aviso.textContent=`Conexão temporariamente interrompida. Tentando retomar o acompanhamento (${falhasStatus}/60)...`;}
    await new Promise(resolve=>setTimeout(resolve,espera));
    continue;
   }
   if(st.atualizado_em!==ultimoEstado){ultimoEstado=st.atualizado_em;ultimoAvanco=Date.now();}
   const pct=Math.max(0,Math.min(100,Number(st.progresso)||0));
   const resultados=st.resultados||[];
   const detalhe=document.getElementById('impTodosDetalhe');
   box.querySelector('.progress-head').innerHTML=`<strong>${eImp(st.mensagem||'Importando...')}</strong><span>${pct}%</span>`;
   box.querySelector('.progress-bar').style.width=pct+'%';
   if(detalhe){
    detalhe.innerHTML=`<p><strong>Campus em processamento:</strong> ${eImp(st.campus_atual||'Aguardando início')} · ${st.campus_indice||0}/${st.total_campi||d.campi||0}${st.fase?` · <strong>Fase:</strong> ${eImp(st.fase)}`:''} · <span id="impTodosAtividade">Atualizando...</span></p>`+
    `<p>Documentos importados: <strong>${Number(st.documentos)||0}</strong> · Impactos: <strong>${Number(st.impactos)||0}</strong></p>`+
    (resultados.length?`<div class="table-wrapper"><table class="audit-table"><thead><tr><th>Campus</th><th>Status</th><th>Documentos</th><th>Impactos</th><th>Observação</th></tr></thead><tbody>${resultados.map(x=>`<tr><td>${eImp(x.campus)}</td><td>${eImp(x.status)}</td><td>${Number(x.documentos)||0}</td><td>${Number(x.impactos)||0}</td><td>${eImp(x.erro||x.aviso||'—')}</td></tr>`).join('')}</tbody></table></div>`:'<p class="note">Aguardando o primeiro campus concluir...</p>');
   }
   if(['concluida','concluida_com_alerta','erro'].includes(st.status)){
    box.querySelector('.progress-head strong').textContent=st.mensagem||'Importação finalizada.';
    if(st.erro&&detalhe)detalhe.insertAdjacentHTML('beforeend',`<p class="error">${eImp(st.erro)}</p>`);
    break;
   }
  }
 }catch(e){
  box.insertAdjacentHTML('beforeend',`<p class="error" style="margin-top:10px"><strong>Importação não concluída:</strong> ${eImp(e.message)}</p>`);
 }finally{
  if(cronometro)clearInterval(cronometro);
  b.disabled=false;
  if(typeof carregarAuditoriaImp==='function')carregarAuditoriaImp();
 }
};
