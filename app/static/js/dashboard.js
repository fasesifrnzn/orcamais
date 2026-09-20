function moeda(v){return new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(Number(v)||0)}
function aplicarMascaraData(el){if(!el)return;el.addEventListener('input',()=>{let v=el.value.replace(/\D/g,'').slice(0,8);if(v.length>4)v=v.slice(0,2)+'/'+v.slice(2,4)+'/'+v.slice(4);else if(v.length>2)v=v.slice(0,2)+'/'+v.slice(2);el.value=v})}
function dataValidaBR(v){const m=/^(\d{2})\/(\d{2})\/(\d{4})$/.exec(v||'');if(!m)return false;const d=new Date(+m[3],+m[2]-1,+m[1]);return d.getFullYear()===+m[3]&&d.getMonth()===+m[2]-1&&d.getDate()===+m[1]}
function params(){const campus=document.getElementById('campus').value,inicio=document.getElementById('inicio').value,fim=document.getElementById('fim').value;if(!dataValidaBR(inicio)||!dataValidaBR(fim))throw Error('Informe as datas no formato DD/MM/AAAA.');return {campus,inicio,fim}}
function status(html){document.getElementById('status').innerHTML=html}
function barra(p){return `<div class="progress-area"><div class="progress-head"><strong>Importação em andamento</strong><span>${p}%</span></div><div class="progress-track"><div class="progress-bar" style="width:${p}%"></div></div></div>`}
async function carregarResumo(){const p=params(),tb=document.querySelector('#resumo tbody');try{const r=await fetch(`/api/resumo?campus=${encodeURIComponent(p.campus)}`),d=await r.json();if(!r.ok)throw Error(d.erro);const meses=Object.keys(d).filter(k=>/^\d{4}-\d{2}$/.test(k)).sort();tb.innerHTML=meses.length?meses.map(m=>{const x=d[m];const alerta=x.portal_divergente?` <span title="Há divergência com o consolidado do Portal; o valor do Portal foi adotado no fechamento." aria-label="Portal prevaleceu">⚠ Portal</span>`:(x.divergencias?` <span title="Há movimento(s) com divergência na API neste mês." aria-label="Divergência API">⚠</span>`:'');return `<tr><td>${m}</td><td class="link-value" onclick="abrirDocumentos('${m}',1)">${moeda(x.Empenhado)}${alerta}</td><td class="link-value" onclick="abrirDocumentos('${m}',2)">${moeda(x.Liquidado)}</td><td class="link-value" onclick="abrirDocumentos('${m}',3)">${moeda(x['Pago 2026'])}</td><td class="link-value" onclick="abrirDocumentos('${m}',3,true)">${moeda(x['RP Pago'])}</td></tr>`}).join(''):'<tr><td colspan="5">Nenhum dado importado para este campus.</td></tr>';await carregarOrcamento();await carregarAcoes();await carregarEmpenhos();await carregarFonteAtualizacao()}catch(e){tb.innerHTML=`<tr><td colspan="5">${e.message}</td></tr>`}}
async function carregarFonteAtualizacao(){try{const r=await fetch('/api/fonte-atualizacao');const d=await r.json();const el=document.getElementById('sourceFreshness');if(!el)return;el.innerHTML=`<strong>Fonte:</strong> ${d.fonte||'Portal da Transparência'} · <strong>Dados atualizados até:</strong> ${d.dados_atualizados_ate||'não informado'} · <strong>Referência:</strong> ${d.consultado_em||'—'}<br><small>${d.observacao||''}</small>`}catch(e){const el=document.getElementById('sourceFreshness');if(el)el.innerHTML='<strong>Fonte:</strong> Portal da Transparência · não foi possível carregar a data de atualização da fonte.'}}

async function carregarOrcamento(){const c=document.getElementById('campus').value;const r=await fetch(`/api/orcamento?campus=${encodeURIComponent(c)}&ano=2026`),d=await r.json();const box=document.getElementById('orcamentoCards');if(!d){box.innerHTML='<div class="metric wide"><span>Orçamento</span><strong>Cadastre o orçamento deste campus</strong><a href="/orcamento">Cadastrar orçamento</a></div>';return}box.innerHTML=`<div class="metric"><span>Orçamento atualizado</span><strong>${moeda(d.dotacao_atualizada)}</strong></div><div class="metric"><span>Empenhado · ${d.percentuais.empenhado.toFixed(1)}%</span><strong>${moeda(d.empenhado)}</strong></div><div class="metric"><span>Liquidado · ${d.percentuais.liquidado.toFixed(1)}%</span><strong>${moeda(d.liquidado)}</strong></div><div class="metric"><span>Pago 2026 · ${d.percentuais.pago.toFixed(1)}%</span><strong>${moeda(d.pago)}</strong></div><div class="metric"><span>Saldo de RP</span><strong>${moeda(d.saldo_rp)}</strong></div>`}
async function carregarAcoes(){const c=document.getElementById('campus')?.value;if(!c)return;const tb=document.querySelector('#acoes tbody');try{const r=await fetch(`/api/acoes?campus=${encodeURIComponent(c)}&ano=2026`),d=await r.json();if(!r.ok)throw Error(d.erro||'Erro ao consultar ações');tb.innerHTML=d.length?d.map(x=>`<tr><td>${x.acao}</td><td>${moeda(x.valor)}</td></tr>`).join(''):'<tr><td colspan="2">Nenhum dado.</td></tr>'}catch(e){tb.innerHTML=`<tr><td colspan="2">${e.message}</td></tr>`}}
async function carregarNaturezas(){const c=document.getElementById('campus')?.value;if(!c)return;const tb=document.querySelector('#acoes tbody');if(!tb)return;return carregarAcoes()}
async function carregarEmpenhos(){const c=document.getElementById('campus')?.value;if(!c)return;const tb=document.querySelector('#empenhos tbody');try{const r=await fetch(`/api/empenhos?campus=${encodeURIComponent(c)}&ano=2026`),d=await r.json();tb.innerHTML=d.length?d.map((x,i)=>`<tr><td>${x.fornecedor}</td><td>${x.tipo_fornecedor}</td><td>${x.contrato}</td><td>${moeda(x.empenhado)}</td><td>${moeda(x.liquidado)}</td><td>${moeda(x.pago)}</td><td>${moeda(x.saldo)}</td></tr>`).join(''):'<tr><td colspan="7">Nenhum empenho.</td></tr>'}catch(e){tb.innerHTML=`<tr><td colspan="7">${e.message}</td></tr>`}}
async function abrirDocumentos(mes,fase,rp=false){const c=document.getElementById('campus').value;const r=await fetch(`/api/documentos?campus=${encodeURIComponent(c)}&mes=${mes}&fase=${fase}&rp=${rp?1:0}`),d=await r.json();let rows=d.documentos||[];document.getElementById('modalTitle').textContent=`${fase===1?'Empenhos':fase===2?'Liquidações':(rp?'RP Pago':'Pago 2026')} — ${mes}`;document.querySelector('#modalTable tbody').innerHTML=rows.length?rows.map(x=>`<tr><td>${x.data}</td><td>${x.empenho}${x.divergencia?' <span title="A API retornou valor inconsistente; foi usada aproximação por quantidade × valor unitário. Conferir manualmente.">⚠</span>':''}</td><td>${x.fornecedor}</td><td>${x.contrato}</td><td>${moeda(x.valor)}${x.divergencia?`<br><small>API: ${moeda(x.divergencia_valor_api)} · aprox.: ${moeda(x.divergencia_valor_aproximado)}</small>`:''}</td></tr>`).join(''):'<tr><td colspan="5">Nenhum empenho encontrado para esta célula.</td></tr>';document.getElementById('modal').classList.remove('hidden')}

function fecharModal(){document.getElementById('modal').classList.add('hidden')}
async function testarApi(){
  try{
    const p=params();
    status('<strong>Executando diagnóstico das 3 fases...</strong><p>Consultando a API. Nas fases 2 e 3 serão buscados também todos os empenhos impactados.</p>');
    const r=await fetch(`/api/diagnostico-api-tres-fases?campus=${encodeURIComponent(p.campus)}&inicio=${p.inicio}&fim=${p.fim}`);
    const d=await r.json();
    if(!r.ok) throw Error(d.erro||'Erro no diagnóstico');

    const faseCards=[1,2,3].map(f=>{
      const x=d.fases[String(f)]||{};
      const b=d.banco[String(f)]||{};
      return `<div class="diag-box"><h4>Fase ${f} — ${x.nome||''}</h4>
        <p><strong>API:</strong> HTTP ${x.http_status||'—'} · <strong>Documentos:</strong> ${x.documentos||0} · <strong>Valor dos documentos:</strong> ${moeda(x.valor_documentos)}</p>
        ${f>1?`<p><strong>Impactos:</strong> ${x.impactos||0} · <strong>Liquidado nos impactos:</strong> ${moeda(x.valor_liquidado_impactos)} · <strong>Pago 2026:</strong> ${moeda(x.valor_pago_impactos)} · <strong>RP Pago:</strong> ${moeda(x.valor_rp_pago_impactos)}</p>`:''}
        <p><strong>MySQL:</strong> ${b.documentos||0} documentos · ${moeda(b.valor_documentos)}${f>1?` · ${b.impactos||0} impactos · ${moeda(b.valor_impactos)}`:''}</p>
      </div>`;
    }).join('');

    const f3=d.fases['3']||{};
    const docs=f3.documentos_detalhados||[];
    const rows=docs.map((doc,i)=>{
      const impactos=doc.impactos||[];
      const empenhos=[...new Set(impactos.map(x=>x.empenho).filter(Boolean))].join(', ')||'—';
      const pago=impactos.reduce((a,x)=>a+(Number(x.valor_pago)||0),0);
      const rp=impactos.reduce((a,x)=>a+(Number(x.valor_rp_pago)||0),0);
      return `<tr><td>${i+1}</td><td><strong>${doc.documento_resumido||doc.documento||'—'}</strong><br><small>${doc.documento||''}</small></td><td>${doc.favorecido||'—'}</td><td>${moeda(doc.valor_documento)}</td><td>${empenhos}</td><td>${moeda(pago)}</td><td>${moeda(rp)}</td></tr>`;
    }).join('');

    const detalhePagamento=docs.length?`<div class="diag-box"><h4>Fase 3 — os ${docs.length} documentos de pagamento do dia</h4>
      <p>Esta tabela mostra o valor do documento OB e, separadamente, os valores efetivamente classificados pelos impactos como <strong>Pago 2026</strong> e <strong>RP Pago</strong>.</p>
      <div class="table-wrapper"><table><thead><tr><th>#</th><th>Documento</th><th>Favorecido</th><th>Valor OB</th><th>Empenho(s) impactado(s)</th><th>Pago 2026</th><th>RP Pago</th></tr></thead><tbody>${rows}</tbody></table></div>
    </div>`:'<div class="diag-box"><h4>Fase 3</h4><p>Nenhum documento de pagamento retornado.</p></div>';

    const impactos=f3.impactos_todos||[];
    const impactoRows=impactos.map((x,i)=>`<tr><td>${i+1}</td><td>${x.documento_origem||'—'}</td><td><strong>${x.empenho||'—'}</strong></td><td>${x.subitem||'—'}</td><td>${moeda(x.valor_pago)}</td><td>${moeda(x.valor_rp_pago)}</td></tr>`).join('');
    const detalheImpactos=impactos.length?`<details class="diag-box"><summary><strong>Ver todos os ${impactos.length} impactos da fase 3</strong></summary><div class="table-wrapper"><table><thead><tr><th>#</th><th>Documento OB</th><th>Empenho</th><th>Subitem</th><th>Pago 2026</th><th>RP Pago</th></tr></thead><tbody>${impactoRows}</tbody></table></div></details>`:'';

    status(`<h3>Diagnóstico — ${d.data}</h3><p><strong>UG:</strong> ${d.ug} · <strong>Gestão:</strong> ${d.gestao}</p>${faseCards}${detalhePagamento}${detalheImpactos}<details><summary>Ver resposta técnica completa</summary><pre>${JSON.stringify(d,null,2)}</pre></details><p class="note">${d.observacao||''}</p>`);
  }catch(e){status(`<strong>Erro:</strong> ${e.message}`)}
}

async function auditarPeriodo(){
  try{
    const p=params();
    status('<strong>Executando auditoria do período...</strong><p>Consultando a API dia a dia e comparando com o MySQL. Não altera os dados.</p>');
    const r=await fetch(`/api/auditoria-periodo?campus=${encodeURIComponent(p.campus)}&inicio=${p.inicio}&fim=${p.fim}`);
    const d=await r.json();
    if(!r.ok) throw Error(d.erro||'Erro na auditoria');
    const linhas=d.dias.map(x=>{
      const f1=x.api['1'], b1=x.mysql['1'];
      const f2=x.api['2'], b2=x.mysql['2'];
      const f3=x.api['3'], b3=x.mysql['3'];
      const diff=(v)=>Math.abs(Number(v||0))<0.005?'OK':moeda(v);
      return `<tr><td>${x.data}</td><td>${moeda(f1.valor)}</td><td>${moeda(b1.valor)}</td><td>${diff(x.diferencas['1'])}</td><td>${moeda(f2.valor)}</td><td>${moeda(b2.valor)}</td><td>${diff(x.diferencas['2'])}</td><td>${moeda(f3.pago_2026)}</td><td>${moeda(b3.pago_2026)}</td><td>${moeda(f3.rp_pago)}</td><td>${moeda(b3.rp_pago)}</td></tr>`;
    }).join('');
    const t=d.totais;
    status(`<h3>Auditoria API × MySQL — ${d.inicio} a ${d.fim}</h3>
      <div class="diag-box"><p><strong>Fase 1 — Empenhado:</strong> API ${moeda(t['1'].api)} · MySQL ${moeda(t['1'].mysql)} · Diferença ${moeda(t['1'].diferenca)}</p>
      <p><strong>Fase 2 — Liquidado:</strong> API ${moeda(t['2'].api)} · MySQL ${moeda(t['2'].mysql)} · Diferença ${moeda(t['2'].diferenca)}</p>
      <p><strong>Pago 2026:</strong> API ${moeda(t['3_pago_2026'].api)} · MySQL ${moeda(t['3_pago_2026'].mysql)} · Diferença ${moeda(t['3_pago_2026'].diferenca)}</p>
      <p><strong>RP Pago:</strong> API ${moeda(t['3_rp_pago'].api)} · MySQL ${moeda(t['3_rp_pago'].mysql)} · Diferença ${moeda(t['3_rp_pago'].diferenca)}</p></div>
      <div class="table-wrapper"><table><thead><tr><th>Data</th><th colspan="3">Empenhado</th><th colspan="3">Liquidado</th><th colspan="2">Pago 2026</th><th colspan="2">RP Pago</th></tr><tr><th></th><th>API</th><th>MySQL</th><th>Dif.</th><th>API</th><th>MySQL</th><th>Dif.</th><th>API</th><th>MySQL</th><th>API</th><th>MySQL</th></tr></thead><tbody>${linhas}</tbody></table></div>
      <p class="note">${d.observacao}</p>`);
  }catch(e){status(`<strong>Erro:</strong> ${e.message}`)}
}

async function acompanharImportacao(id){while(true){await new Promise(x=>setTimeout(x,1000));const r=await fetch(`/api/importacao/status/${id}`),d=await r.json();if(!r.ok){status(`<strong>Erro:</strong> ${d.erro}`);return}status(`${barra(Number(d.progresso||0))}<p><strong>Campus:</strong> ${d.campus} · <strong>Período:</strong> ${d.inicio} a ${d.fim}</p><p>${d.mensagem||''}</p><p><strong>Data:</strong> ${d.data_atual||'—'} · <strong>Fase:</strong> ${d.fase||'—'} · <strong>Documentos:</strong> ${d.documentos||0} · <strong>Impactos:</strong> ${d.impactos||0}</p>`);if(d.status==='concluida'){status(`${barra(100)}<h3>Importação concluída</h3><p><strong>Documentos:</strong> ${d.documentos||0} · <strong>Impactos:</strong> ${d.impactos||0}</p>`);await carregarResumo();return}if(d.status==='erro'){status(`<h3>Importação interrompida</h3><p class="error"><strong>Erro:</strong> ${d.erro||d.mensagem}</p><p>Os dados já confirmados permanecem salvos.</p>`);return}}}
async function importarPeriodo(fase=null){try{const p=params(),forcar=document.getElementById('forcar').checked?1:0;const nomes={1:'Empenhos',2:'Liquidações',3:'Pagamentos'};const alvo=fase?`Reprocessar ${nomes[fase]}`:'Importar período completo';if(!confirm(`${alvo} de ${document.getElementById('campus').selectedOptions[0].text} de ${p.inicio} a ${p.fim}?`))return;document.querySelectorAll('.phase-btn,.importar-btn').forEach(b=>b.disabled=true);status(`${barra(0)}<p>Iniciando ${alvo.toLowerCase()}...</p>`);let url=`/importar?campus=${encodeURIComponent(p.campus)}&inicio=${encodeURIComponent(p.inicio)}&fim=${encodeURIComponent(p.fim)}&forcar=${forcar}`;if(fase)url+=`&fase=${fase}`;const r=await fetch(url),d=await r.json();if(!r.ok)throw Error(d.erro);await acompanharImportacao(d.job_id)}catch(e){status(`<strong>Erro:</strong> ${e.message}`)}finally{document.querySelectorAll('.phase-btn,.importar-btn').forEach(b=>b.disabled=false)}}
function brParaIso(v){const m=/^(\d{2})\/(\d{2})\/(\d{4})$/.exec(v||'');return m?`${m[3]}-${m[2]}-${m[1]}`:''}
function isoParaBr(v){const m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(v||'');return m?`${m[3]}/${m[2]}/${m[1]}`:''}
function abrirCalendario(campo){const picker=document.getElementById(campo+'Picker');const texto=document.getElementById(campo);if(!picker||!texto)return;picker.value=brParaIso(texto.value);if(typeof picker.showPicker==='function')picker.showPicker();else picker.click()}
function sincronizarCalendario(campo){const picker=document.getElementById(campo+'Picker');const texto=document.getElementById(campo);if(!picker||!texto)return;picker.addEventListener('change',()=>{if(picker.value)texto.value=isoParaBr(picker.value)})}

async function validarPortal(){
  try{
    const p=params();
    status('<strong>Validando contra o consolidado do Portal...</strong><p>Os valores da API são comparados mês a mês. Em caso de divergência, o Portal será adotado como valor final e a diferença ficará registrada.</p>');
    const r=await fetch(`/api/validacao-portal?campus=${encodeURIComponent(p.campus)}&inicio=${encodeURIComponent(p.inicio)}&fim=${encodeURIComponent(p.fim)}`);
    const d=await r.json();
    if(!r.ok) throw Error(d.erro||'Erro na validação Portal');
    const linhas=(d.meses||[]).map(x=>{
      const c=(campo)=>{const a=Number(x.api[c]||0),p=Number(x.portal[c]||0);return Math.abs(a-p)<0.01?'OK':moeda(a-p)};
      const origem=(campo)=>x.origem[campo]==='PORTAL'?'<strong>PORTAL</strong>':'API';
      const portal=x.portal; if(!portal) return `<tr><td>${x.mes}</td><td colspan=16>Sem referência Portal para este mês — API mantida como fechamento.</td></tr>`; return `<tr><td>${x.mes}</td><td>${moeda(x.api.empenhado)}</td><td>${moeda(portal.empenhado)}</td><td>${c('empenhado')}</td><td>${moeda(x.final.empenhado)} · ${origem('empenhado')}</td><td>${moeda(x.api.liquidado)}</td><td>${moeda(portal.liquidado)}</td><td>${c('liquidado')}</td><td>${moeda(x.final.liquidado)} · ${origem('liquidado')}</td><td>${moeda(x.api.pago_2026)}</td><td>${moeda(portal.pago_2026)}</td><td>${c('pago_2026')}</td><td>${moeda(x.final.pago_2026)} · ${origem('pago_2026')}</td><td>${moeda(x.api.rp_pago)}</td><td>${moeda(portal.rp_pago)}</td><td>${c('rp_pago')}</td><td>${moeda(x.final.rp_pago)} · ${origem('rp_pago')}</td></tr>`;
    }).join('');
    status(`<h3>Validação ORÇA+ × Portal</h3><p><strong>Modo:</strong> ${d.modo} · <strong>Consultado:</strong> ${d.consultado_em||'—'}</p><p class="note">Regra: se API e Portal divergirem, o valor do Portal é usado no fechamento. O valor da API permanece armazenado para auditoria.</p><div class="table-wrapper"><table><thead><tr><th rowspan="2">Mês</th><th colspan="4">Empenhado</th><th colspan="4">Liquidado</th><th colspan="4">Pago 2026</th><th colspan="4">RP Pago</th></tr><tr><th>API</th><th>Portal</th><th>Dif.</th><th>Final</th><th>API</th><th>Portal</th><th>Dif.</th><th>Final</th><th>API</th><th>Portal</th><th>Dif.</th><th>Final</th><th>API</th><th>Portal</th><th>Dif.</th><th>Final</th></tr></thead><tbody>${linhas}</tbody></table></div>`);
    await carregarResumo();
  }catch(e){status(`<strong>Erro:</strong> ${e.message}`)}
}

document.addEventListener('DOMContentLoaded',()=>{aplicarMascaraData(document.getElementById('inicio'));aplicarMascaraData(document.getElementById('fim'));sincronizarCalendario('inicio');sincronizarCalendario('fim');carregarResumo();document.getElementById('campus')?.addEventListener('change',carregarResumo);document.getElementById('modal')?.addEventListener('click',e=>{if(e.target.id==='modal')fecharModal()})})

async function diagnosticarEmpenho(){
  try{
    const campus=document.getElementById('campus').value;
    const inicio=document.getElementById('inicio').value;
    if(!dataValidaBR(inicio)) throw Error('Informe a data inicial no formato DD/MM/AAAA.');
    const campo=document.getElementById('empenhoDiagnostico');
    const alvo=(campo?.value||'').trim().toUpperCase();
    if(!alvo) throw Error('Informe o número do empenho. Ex.: 2026NE000001');
    status('<strong>Diagnóstico da fase 1...</strong><p>Consultando a API com UG, sem UG e datas próximas. Não altera os dados.</p>');
    const url=`/api/diagnostico-empenho?campus=${encodeURIComponent(campus)}&inicio=${encodeURIComponent(inicio)}&empenho=${encodeURIComponent(alvo)}`;
    const r=await fetch(url),d=await r.json();
    if(!r.ok)throw Error(d.erro||'Erro no diagnóstico');
    const alvoTxt=d.empenho_alvo||'nenhum empenho específico';
    const renderRows=(rows)=>rows.map(x=>`<tr><td>${x.documentoResumido||x.documento||x.codigoDocumento||'—'}</td><td>${x.data||'—'}</td><td>${x.favorecido||x.nomeFavorecido||'—'}</td><td>${moeda(x.valor)}</td></tr>`).join('');
    const proximos=(d.datas_proximas||[]).map(x=>`<tr><td>${x.data}</td><td>${x.documentos}</td><td>${moeda(x.valor)}</td><td>${x.alvo_encontrado||0}</td></tr>`).join('');
    status(`<h3>Diagnóstico da fase 1 — ${d.data}</h3>
      <div class="diag-box"><p><strong>UG:</strong> ${d.ug} · <strong>Gestão:</strong> ${d.gestao} · <strong>Alvo:</strong> ${alvoTxt}</p>
      <p><strong>Com UG:</strong> ${d.consulta_com_ug.documentos} documentos · ${moeda(d.consulta_com_ug.valor)} · <strong>Alvo encontrado:</strong> ${d.consulta_com_ug.alvo_encontrado.length}</p>
      <p><strong>Sem UG:</strong> ${d.consulta_sem_ug.documentos} documentos · ${moeda(d.consulta_sem_ug.valor)} · <strong>Alvo encontrado:</strong> ${d.consulta_sem_ug.alvo_encontrado.length}</p></div>
      <div class="diag-box"><h4>Resultado com UG</h4><div class="table-wrapper"><table><thead><tr><th>Empenho</th><th>Data</th><th>Favorecido</th><th>Valor</th></tr></thead><tbody>${renderRows(d.consulta_com_ug.alvo_encontrado.length?d.consulta_com_ug.alvo_encontrado:d.consulta_com_ug.alvo_encontrado)}</tbody></table></div></div>
      <div class="diag-box"><h4>Resultado sem filtro de UG</h4><div class="table-wrapper"><table><thead><tr><th>Empenho</th><th>Data</th><th>Favorecido</th><th>Valor</th></tr></thead><tbody>${renderRows(d.consulta_sem_ug.alvo_encontrado)}</tbody></table></div></div>
      <div class="diag-box"><h4>Datas próximas</h4><div class="table-wrapper"><table><thead><tr><th>Data</th><th>Documentos</th><th>Valor</th><th>Alvo encontrado</th></tr></thead><tbody>${proximos}</tbody></table></div></div>
      <details><summary>Ver resposta técnica completa</summary><pre>${JSON.stringify(d,null,2)}</pre></details><p class="note">${d.observacao}</p>`);
  }catch(e){status(`<strong>Erro:</strong> ${e.message}`)}
}
