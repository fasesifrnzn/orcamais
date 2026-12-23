
(()=>{
 const $=id=>document.getElementById(id), campus=()=>new URLSearchParams(location.search).get('campus')||'natal-zona-norte';
 const meses=['Jan','Fev','Mar','Abr','Mai','Jun','Jul','Ago','Set','Out','Nov','Dez']; let ordenacaoMatriz={chave:'contrato',direcao:1}; let faturas=[], configContratos={contratos:[],vinculos:[],fornecedores:[]}, contratoModalAtual='', faturaAtual=null, pagamentosDisponiveis=[], saldoDisponivelAlocacao=0, retornoEscolha=null;
 const fmt=v=>Number(v||0).toLocaleString('pt-BR',{style:'currency',currency:'BRL'});
 const fmtMatriz=v=>Number(v||0).toLocaleString('pt-BR',{style:'currency',currency:'BRL',minimumFractionDigits:2,maximumFractionDigits:2});
 const iconeVinculoSiafi='<span class="fatura-siafi-indicator" title="Possui documento de pagamento vinculado ao SIAFI" aria-label="Possui documento vinculado ao SIAFI"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10 13a5 5 0 0 0 7.1 0l3-3a5 5 0 0 0-7.1-7.1l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.1 0l-3 3A5 5 0 0 0 11 21.1l1.7-1.7"/></svg></span>' ;
 const iconeVinculoAutomatico='<span class="fatura-auto-indicator" title="Vinculação automática: identificada pelo número do processo na descrição do pagamento" aria-label="Vinculação automática"><svg viewBox="0 0 24 24"><path d="M12 3v3M9 3h6M5 9h14v10H5zM9 13h.01M15 13h.01M9 16h6M3 11v6M21 11v6"/></svg></span>' ;
 const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const pagoConsiderado=f=>f?.pagamento_manual?Number(f.valor_fatura||0):Number(f?.total_pago_calculado??(f?.pagamentos||[]).reduce((s,p)=>s+Number(p.total||0),0));
 const faturaAtendeQuitacaoCompetencia=f=>{if(f?.pagamento_manual)return true;const pagamentos=f?.pagamentos||[],automaticos=f?.pagamentos_automaticos||[],temVinculo=Number(f?.pagamentos_quantidade||0)>0||pagamentos.length>0||automaticos.length>0;const valor=Number(f?.valor_fatura||0),pago=pagoConsiderado(f),percentual=valor>0?Math.min(100,pago/valor*100):0;return temVinculo&&percentual>85;};
 const competenciaPaga=arr=>arr.length>0&&arr.every(faturaAtendeQuitacaoCompetencia);
 const abasFaturas=[['tab-controle-faturas','painel-tab-controle'],['tab-lista-processos','painel-tab-processos']];
 function ativarAbaFaturas(id){abasFaturas.forEach(([botao,painel])=>{const ativo=botao===id;$(botao).classList.toggle('active',ativo);$(botao).setAttribute('aria-selected',String(ativo));$(painel).hidden=!ativo;});}
 abasFaturas.forEach(([botao])=>$(botao).addEventListener('click',()=>ativarAbaFaturas(botao)));
 async function carregarIndicadoresProcessos(){
  try{
   const ano=Number($('ano-faturas').value||new Date().getFullYear());
   const params=new URLSearchParams({ano:String(ano),campus:campus(),resumo:'1'});
   const r=await fetch('/api/processos-pagamento?'+params);const d=await r.json();if(!r.ok)throw Error(d.erro||'Falha ao consultar indicadores');
   const k=d.kpis||{};
   $('kpi-total-processos').textContent=Number(k.total||0).toLocaleString('pt-BR');
   $('kpi-pendentes-suap').textContent=Number(k.pendentes||0).toLocaleString('pt-BR');
   $('kpi-pendentes-siafi').textContent=Number(k.aguardando||0).toLocaleString('pt-BR');
   $('kpi-pagos-siafi').textContent=Number(k.pagos||0).toLocaleString('pt-BR');
   $('kpi-valor-total').textContent=`Valor cadastrado: ${fmt(Number(k.valor_total||0))}`;
  }catch(e){$('kpi-valor-total').textContent='Indicadores indisponíveis';}
 }
 carregarIndicadoresProcessos();
 function ordenarLinhasMatriz(atualizarDirecao=true){
  const tbody=$('linhas-faturas');
  const linhas=[...tbody.querySelectorAll('tr')].filter(tr=>tr.dataset.sortContrato!==undefined);const totalRow=tbody.querySelector('tr.linha-total-geral');
  const chave=ordenacaoMatriz.chave,dir=ordenacaoMatriz.direcao;
  linhas.sort((a,b)=>{
   let va,vb;
   if(chave==='contrato'){va=a.dataset.sortContrato||'';vb=b.dataset.sortContrato||'';return va.localeCompare(vb,'pt-BR',{sensitivity:'base'})*dir;}
   if(chave==='total'){va=Number(a.dataset.sortTotal||0);vb=Number(b.dataset.sortTotal||0);}
   else if(chave.startsWith('mes:')){const m=Number(chave.split(':')[1]);va=Number(a.querySelector(`td[data-mes-col="${m}"]`)?.dataset.sortValor||0);vb=Number(b.querySelector(`td[data-mes-col="${m}"]`)?.dataset.sortValor||0);}
   else return 0;
   return (va-vb)*dir || (a.dataset.sortContrato||'').localeCompare(b.dataset.sortContrato||'','pt-BR');
  });
  linhas.forEach(tr=>tbody.appendChild(tr));if(totalRow)tbody.appendChild(totalRow);
  document.querySelectorAll('#tabela-matriz-faturas .faturas-sort').forEach(btn=>{const ativo=btn.dataset.sortKey===chave;btn.setAttribute('aria-pressed',String(ativo));const seta=btn.querySelector('span');if(seta)seta.textContent=ativo?(dir===1?'↑':'↓'):'↕';});
 }
 document.querySelector('#tabela-matriz-faturas thead').addEventListener('click',e=>{
  const btn=e.target.closest('.faturas-sort');if(!btn)return;
  const chave=btn.dataset.sortKey;
  if(ordenacaoMatriz.chave===chave)ordenacaoMatriz.direcao*=-1;else{ordenacaoMatriz.chave=chave;ordenacaoMatriz.direcao=chave==='contrato'?1:-1;}
  ordenarLinhasMatriz();
 });
 function aplicarFiltrosMatriz(){
  const tipo=document.querySelector('.faturas-tipo-tab.active')?.dataset.tipo||'',situacao=$('filtro-situacao-faturas').value;
  document.querySelectorAll('#linhas-faturas tr').forEach(tr=>{
   if(tr.classList.contains('linha-total-geral')){tr.hidden=false;return;}
   const tipoLinha=tr.dataset.tipoContrato||'';let temCelula=false;
   tr.querySelectorAll('td[data-contrato][data-mes]').forEach(td=>{
    const codigo=td.dataset.contrato,m=Number(td.dataset.mes),arr=faturas.filter(f=>(f.contrato||'SEM CONTRATO')===codigo&&Number(String(f.competencia||'').slice(0,2)||f.mes)===m&&Number(String(f.competencia||'').slice(-4)||f.ano)===Number($('ano-faturas').value));
    const total=arr.reduce((a,f)=>a+Number(f.valor_fatura||0),0),pago=arr.reduce((a,f)=>a+pagoConsiderado(f),0);let ok=true;
    if(situacao==='sem')ok=!arr.length;else if(situacao==='pendente')ok=arr.length>0&&pago<=0;else if(situacao==='parcial')ok=pago>0&&pago<total-.009;else if(situacao==='completa')ok=total>0&&pago>=total-.009;
    td.hidden=!ok;if(ok)temCelula=true;
   });
   const semTipo=tipo==='__sem_tipo__'&&!tipoLinha;
   tr.hidden=(!!tipo&&tipo!=='__sem_tipo__'&&tipoLinha!==tipo)||(tipo==='__sem_tipo__'&&!semTipo)||!temCelula;
  });
 }

 function construirEstimativas(rows, ano){
  const hoje=new Date(), anoAtual=hoje.getFullYear(), mesAtual=hoje.getMonth()+1, estimativas=new Map();
  const refs=configContratos.referencias||[];
  for(const g of rows){
   const contrato=(configContratos.contratos||[]).find(c=>String(c.codigo)===String(g.contrato));
   if(!contrato)continue;
   const refLista=refs.filter(r=>Number(r.contrato_id)===Number(contrato.id)&&Number(r.exercicio)<=ano).sort((a,b)=>Number(b.exercicio)-Number(a.exercicio));
   if(!refLista.length)continue;
   const base=refLista[0], anoBase=Number(base.exercicio), valorBase=Number(base.valor||0);
   if(!(valorBase>0))continue;
   const mesRenovacao=Number(contrato.mes_renovacao||0), taxa=Number(contrato.reajuste_percentual??5)/100;
   const reais=g.meses.map(a=>a.reduce((sum,f)=>sum+Number(f.valor_fatura||0),0));
   // A projeção é individual por contrato: começa após a última competência
   // com fatura real, e não apenas no mês corrente ou no último mês do ano.
   const indicesReais=reais.reduce((acc,v,i)=>{if(v>0)acc.push(i+1);return acc;},[]);
   if(ano<anoAtual)continue;
   let primeiroMesProjetado;
   if(indicesReais.length){
    primeiroMesProjetado=Math.max(...indicesReais)+1;
   }else{
    // Sem faturas no exercício: em exercício futuro projeta o ano inteiro;
    // no exercício corrente, não estima competências anteriores ao mês atual.
    primeiroMesProjetado=ano>anoAtual?1:mesAtual;
   }
   for(let m=primeiroMesProjetado;m<=12;m++){
    if(reais[m-1]>0)continue;
    // Antes do mês de renovação, mantém o valor anterior; a partir dele, aplica reajuste anual acumulado.
    let expoente=mesRenovacao?Math.max(0,ano-anoBase):0;
    if(mesRenovacao && m<mesRenovacao && ano>anoBase)expoente=Math.max(0,expoente-1);
    const valor=valorBase*Math.pow(1+taxa,expoente);
    if(valor>0)estimativas.set(`${g.contrato}|${m}`,valor);
   }
  }
  return estimativas;
 }
 function renderTotaisMatriz(){
  const tbody=$('linhas-faturas');if(!tbody)return;
  const ano=Number($('ano-faturas').value||0), totais=Array(12).fill(0);let totalReal=0,totalProjetado=0;
  const linhas=[...tbody.querySelectorAll('tr[data-sort-contrato]')].filter(tr=>!tr.hidden);
  const rows=linhas.map(tr=>({contrato:tr.dataset.sortContrato,meses:Array.from({length:12},(_,i)=>faturas.filter(f=>(f.contrato||'SEM CONTRATO')===tr.dataset.sortContrato&&Number(String(f.competencia||'').slice(0,2)||f.mes)===i+1&&Number(String(f.competencia||'').slice(-4)||f.ano)===ano))}));
  const estimativas=construirEstimativas(rows,ano);
  rows.forEach(g=>g.meses.forEach((arr,i)=>{const real=arr.reduce((s,f)=>s+Number(f.valor_fatura||0),0);const est=estimativas.get(`${g.contrato}|${i+1}`)||0;totais[i]+=real+est;totalReal+=real;totalProjetado+=real+est;}));
  let tr=tbody.querySelector('tr.linha-total-geral');if(!tr){tr=document.createElement('tr');tr.className='linha-total-geral';tr.innerHTML='<th scope="row">TOTAL GERAL</th>'+totais.map((_,i)=>`<td data-mes-col="${i+1}"></td>`).join('')+'<td></td>';tbody.appendChild(tr);}
  tr.querySelectorAll('td[data-mes-col]').forEach((td,i)=>{td.innerHTML=`<span class="total-geral-valor" title="Real + estimado: ${esc(fmt(totais[i]))}">${esc(fmt(totais[i]))}</span>`;});
  const anual=tr.querySelector('td:last-child');if(anual)anual.innerHTML=`<span class="total-geral-valor" title="Realizado: ${esc(fmt(totalReal))}&#10;Projetado: ${esc(fmt(totalProjetado))}"><strong>${esc(fmt(totalReal))}</strong><small style="display:block;color:#718077;font-weight:500">Proj.: ${esc(fmt(totalProjetado))}</small></span>`;
 }
 function renderizarAbasTipos(){
  const box=document.querySelector('.faturas-tipo-tabs');if(!box)return;
  const ativo=box.querySelector('.faturas-tipo-tab.active')?.dataset.tipo||'';
  const tipos=configContratos.tipos_contrato||[];
  box.innerHTML='<button type="button" class="faturas-tipo-tab '+(ativo===''?'active':'')+'" data-tipo="" role="tab" aria-selected="'+(ativo===''?'true':'false')+'">Todos</button>'+tipos.map(t=>`<button type="button" class="faturas-tipo-tab ${ativo===t?'active':''}" data-tipo="${esc(t)}" role="tab" aria-selected="${ativo===t?'true':'false'}">${esc(t)}</button>`).join('')+'<button type="button" class="faturas-tipo-tab '+(ativo==='__sem_tipo__'?'active':'')+'" data-tipo="__sem_tipo__" role="tab" aria-selected="'+(ativo==='__sem_tipo__'?'true':'false')+'">Não informado</button>';
 }
 async function carregar(){ $('resumo-faturas').textContent='Carregando processos e faturas...'; $('linhas-faturas').innerHTML='';
  const params=new URLSearchParams({ano:$('ano-faturas').value,campus:campus(),fornecedor:$('fornecedor-faturas').value.trim(),resumo:'1'});
  try{const [r,rc]=await Promise.all([fetch('/api/faturas?'+params),fetch('/api/configuracoes/contratos?campus='+campus()+'&ano='+encodeURIComponent($('ano-faturas').value)+'&filtrar_vigencia=1')]);const d=await r.json();configContratos=rc.ok?await rc.json():{contratos:[],vinculos:[],fornecedores:[],tipos_contrato:[]};renderizarAbasTipos();if(!r.ok)throw Error(d.erro||'Falha ao consultar');faturas=d.faturas||[];
   const mapa=new Map(); for(const c of (configContratos.contratos||[])){mapa.set(c.codigo,{contrato:c.codigo,descricao:c.descricao||'',tipo_contrato:c.tipo_contrato||'',meses:Array.from({length:12},()=>[])});} for(const f of faturas){const contrato=(f.contrato||'').trim()||'SEM CONTRATO';if(!mapa.has(contrato))mapa.set(contrato,{contrato,descricao:'',tipo_contrato:'',meses:Array.from({length:12},()=>[])});let m=Number(String(f.competencia||'').slice(0,2));if(!m||m>12)m=Number(f.mes)||0;if(m>=1&&m<=12)mapa.get(contrato).meses[m-1].push(f);}
   const ordemTipos=new Map((configContratos.tipos_contrato_detalhes||[]).map(t=>[t.nome,Number(t.ordem||0)]));const rows=[...mapa.values()].sort((a,b)=>(ordemTipos.get(a.tipo_contrato)||999999)-(ordemTipos.get(b.tipo_contrato)||999999)||String(a.contrato).localeCompare(String(b.contrato),'pt-BR')); 
   const estimativas=construirEstimativas(rows,Number($('ano-faturas').value));
   $('linhas-faturas').innerHTML=rows.map((g,gi)=>{const total=g.meses.flat().reduce((s,f)=>s+Number(f.valor_fatura||0),0);const estimadoAno=g.meses.reduce((s,arr,mi)=>s+(!arr.length?(estimativas.get(`${g.contrato}|${mi+1}`)||0):0),0);const fornecedores=(configContratos.vinculos||[]).filter(v=>v.contrato_codigo===g.contrato).map(v=>v.fornecedor_nome||v.fornecedor_codigo).filter(Boolean);const nomes=[...new Set(fornecedores)];const cfgContrato=(configContratos.contratos||[]).find(c=>String(c.codigo)===String(g.contrato));const temFaturasAno=g.meses.some(a=>a.length>0);const ativoAno=cfgContrato?.ativo_exercicio!==false;const podeDesativar=ativoAno&&!temFaturasAno;return `<tr data-tipo-contrato="${esc(g.tipo_contrato||'')}" data-sort-contrato="${esc(g.contrato)}" data-sort-total="${total+estimadoAno}"><th><button type="button" class="fatura-row-toggle" aria-expanded="true" aria-label="Recolher linha do contrato ${esc(g.contrato)}" title="Recolher/expandir linha do contrato"></button><button type="button" class="link-contrato-faturas" data-contrato="${esc(g.contrato)}" title="Ver/gerenciar fornecedores">${esc(g.contrato)}</button>${cfgContrato&&podeDesativar?`<button type="button" class="contrato-vigencia-icon" data-vigencia-fatura="${cfgContrato.id}" title="Desativar este contrato no exercício ${esc($('ano-faturas').value)}. Ele deixará de aparecer nesta lista; para reativar, acesse Gerenciamento de contratos." aria-label="Desativar ${esc(g.contrato)} no exercício ${esc($('ano-faturas').value)}"> </button>`:''}<small class="fornecedores-contrato-matriz">${nomes.length?nomes.map(nome=>`<span class="fornecedor-contrato-chip">${esc(nome)}</span>`).join(''):'<span class="fornecedor-contrato-vazio">Nenhum fornecedor vinculado</span>'}</small></th>${g.meses.map((arr,mi)=>{const v=arr.reduce((s,f)=>s+Number(f.valor_fatura||0),0);const estimado=!arr.length?(estimativas.get(`${g.contrato}|${mi+1}`)||0):0;const pago=arr.reduce((s,f)=>s+pagoConsiderado(f),0);const temVinculoSiafi=arr.some(f=>Number(f.pagamentos_quantidade||0)>0);const temVinculoAutomatico=arr.some(f=>(f.pagamentos_automaticos||[]).length>0);const pct=v>0?Math.min(100,pago/v*100):0;const falta=Math.max(0,v-pago);const completo=competenciaPaga(arr);const dica=completo?`Competência considerada paga: todos os lançamentos possuem baixa manual ou vínculo de pagamento com mais de 85% pago. Total registrado: ${fmt(pago)} de ${fmt(v)}.`:`Pago/alocado: ${fmt(pago)} de ${fmt(v)}. Falta pagar: ${fmt(falta)}.`;const valorCelula=arr.length?v:estimado;return `<td class="${arr.length?'fatura-cadastrada':''} ${completo?'fatura-paga-matriz':''} ${estimado?'fatura-estimada-matriz':''}" data-sort-valor="${valorCelula}" data-mes-col="${mi+1}" data-contrato="${esc(g.contrato)}" data-mes="${mi+1}" title="${estimado?`Estimativa com base no valor de referência: ${fmt(estimado)}. Cadastre a fatura para substituir pelo valor real.`:'Duplo clique para cadastrar; clique para ver processos'}">${arr.length?`<span class="fatura-valor-matriz" title="${esc(fmt(v))}">${esc(fmtMatriz(v))}</span><small class="fatura-qtd">${arr.length} ${arr.length===1?'fatura':'faturas'}</small><div class="progresso-fatura" title="${esc(dica)}"><div style="width:${pct}%;background:${completo?'#16803c':'#2f75c9'}"></div></div><div class="fatura-percentual-linha"><small class="fatura-percentual" title="${esc(dica)}">${Math.round(pct)}%</small>${temVinculoSiafi?iconeVinculoSiafi:''}${temVinculoAutomatico?iconeVinculoAutomatico:''}</div>`:estimado?`<span class="fatura-valor-matriz fatura-valor-estimado" title="Estimado: ${esc(fmt(estimado))}">${esc(fmtMatriz(estimado))}</span><small class="fatura-qtd">Estimado</small>`:'<span style="color:#888">＋ Cadastrar</span>'}</td>`}).join('')}<td><strong class="fatura-total-matriz" title="Total real das faturas cadastradas: ${esc(fmt(total))}">${esc(fmtMatriz(total))}</strong><small class="fatura-total-projetado"><span class="fatura-info-projecao" tabindex="0" role="img" aria-label="Informações sobre o valor projetado" title="Valor projetado: soma do total real das faturas cadastradas com as estimativas dos meses futuros ainda sem fatura. A estimativa usa a média dos últimos 12 meses; quando não há histórico suficiente, usa a última fatura real disponível.">i</span><span title="Real + estimado: ${esc(fmt(total+estimadoAno))}">${esc(fmt(total+estimadoAno))}</span></small></td></tr>`}).join('')||'<tr><td colspan="14">Nenhum processo/fatura encontrado. Importe a aba PAGAMENTOS na página Processos.</td></tr>';
   $('resumo-faturas').textContent=`${faturas.length} processo(s)/fatura(s) carregado(s) · ${rows.length} contrato(s)${Number(d.possiveis_duplicidades||0)?` · ${d.possiveis_duplicidades} possível(is) duplicidade(s) para conferir`:''}.`; $('obs-faturas').textContent=d.observacao||'';ordenarLinhasMatriz(false);aplicarFiltrosMatriz();renderTotaisMatriz();
  }catch(e){$('resumo-faturas').textContent='Erro ao carregar: '+e.message;}
 }

 $('linhas-faturas').addEventListener('click',async e=>{
   const vig=e.target.closest('[data-vigencia-fatura]');if(vig){
    const id=Number(vig.dataset.vigenciaFatura),exercicio=Number($('ano-faturas').value);
    if(!confirm(`Desativar este contrato somente no exercício ${exercicio}? O histórico e as faturas de outros anos serão preservados. Para reativar, use a configuração de contratos.`))return;
    vig.disabled=true;
    try{const r=await fetch(`/api/configuracoes/contratos/${id}/vigencia?campus=${encodeURIComponent(campus())}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({exercicio,ativo:false})});const d=await r.json();if(!r.ok)throw Error(d.erro||'Não foi possível alterar a disponibilidade');
     const linha=vig.closest('tr');
     if(linha)linha.remove();
     const restantes=[...$('linhas-faturas').querySelectorAll('tr[data-sort-contrato]')].length;
     $('resumo-faturas').textContent=`${faturas.length} processo(s)/fatura(s) carregado(s) · ${restantes} contrato(s).`;
     renderTotaisMatriz();}
    catch(err){alert(err.message);vig.disabled=false;}return;
   }
   const btn=e.target.closest('.fatura-row-toggle');if(!btn)return;
   e.preventDefault();e.stopPropagation();
   const tr=btn.closest('tr');if(!tr)return;
   const recolhida=tr.classList.toggle('fatura-linha-recolhida');
   btn.setAttribute('aria-expanded',String(!recolhida));
   btn.setAttribute('aria-label',(recolhida?'Expandir':'Recolher')+' linha do contrato '+(tr.dataset.sortContrato||''));
 });
 $('filtro-faturas').addEventListener('submit',e=>{e.preventDefault();carregar()});
 $('filtro-situacao-faturas').addEventListener('change',()=>{aplicarFiltrosMatriz();renderTotaisMatriz();});document.querySelector('.faturas-tipo-tabs').addEventListener('click',e=>{const btn=e.target.closest('.faturas-tipo-tab');if(!btn)return;document.querySelectorAll('.faturas-tipo-tab').forEach(x=>{x.classList.toggle('active',x===btn);x.setAttribute('aria-selected',String(x===btn));});aplicarFiltrosMatriz();renderTotaisMatriz();});
 $('limpar-filtros-faturas').addEventListener('click',()=>{$('fornecedor-faturas').value='';document.querySelectorAll('.faturas-tipo-tab').forEach((x,i)=>{x.classList.toggle('active',i===0);x.setAttribute('aria-selected',String(i===0));});$('filtro-situacao-faturas').value='';carregar();});

 function fornecedoresDoContrato(codigo){
  return [...new Map((configContratos.vinculos||[]).filter(v=>String(v.contrato_codigo||'').trim()===String(codigo||'').trim()).map(v=>[String(v.fornecedor_codigo||v.fornecedor_nome),{codigo:String(v.fornecedor_codigo||''),nome:String(v.fornecedor_nome||v.fornecedor_codigo||'').trim()}])).values()];
 }
 function fornecedorAutomatico(codigo){const xs=fornecedoresDoContrato(codigo);return xs.length===1?xs[0].nome:'';}
 function empenhosDoContrato(codigo){const c=(configContratos.contratos||[]).find(x=>String(x.codigo)===String(codigo));return (configContratos.empenhos||[]).filter(e=>Number(e.contrato_id)===Number(c?.id));}
 function renderEmpenhosFatura(codigo,fornecedor='',selecionado=''){
  const el=$('cad-empenho');if(!el)return;const xs=empenhosDoContrato(codigo);const filtrados=fornecedor?xs.filter(e=>String(e.fornecedor_nome||'').toLowerCase()===String(fornecedor).toLowerCase()||String(e.fornecedor_codigo||'')===String(fornecedor)):xs;
  const lista=fornecedor?filtrados:xs;el.innerHTML='<option value="">Não informado</option>'+lista.map(e=>`<option value="${esc(e.empenho_codigo)}">${esc(e.numero)} · ${esc(e.fornecedor_nome)} · ${fmt(e.valor)}</option>`).join('');el.value=selecionado||'';
 }
 function renderFornecedorCadastro(codigo,selecionado=''){
  const xs=fornecedoresDoContrato(codigo),box=$('cad-context-fornecedor');
  if(xs.length===1){$('cad-fornecedor').value=xs[0].nome;box.innerHTML=`<strong>${esc(xs[0].nome)}</strong><small style="display:block;color:var(--muted,#667)">Selecionado automaticamente</small>`;return;}
  if(xs.length>1){const atual=xs.find(x=>x.nome===selecionado||x.codigo===selecionado)||null;$('cad-fornecedor').value=atual?.nome||'';box.innerHTML=`<select id="cad-fornecedor-select" aria-label="Fornecedor vinculado ao contrato" required style="width:100%"><option value="">Selecione o fornecedor...</option>${xs.map(x=>`<option value="${esc(x.nome)}" ${x.nome===atual?.nome?'selected':''}>${esc(x.nome)}</option>`).join('')}</select>`;box.querySelector('select').addEventListener('change',e=>{$('cad-fornecedor').value=e.target.value;renderEmpenhosFatura(codigo,e.target.value);});return;}
  $('cad-fornecedor').value='';box.innerHTML='<span style="color:#9a6700">Nenhum fornecedor vinculado a este contrato</span>';
 }
 function contextoCompetencia(codigo,mes,ano){return {codigo:codigo||'SEM CONTRATO',mes:Number(mes),ano:Number(ano)};}
 function abrirCadastroCelula(td,forcarNovo=false){
  const codigo=td.dataset.contrato==='SEM CONTRATO'?'':td.dataset.contrato;
  const mes=Number(td.dataset.mes),ano=Number($('ano-faturas').value);
  const fornecedor=fornecedorAutomatico(codigo);
  const cfg=(configContratos.contratos||[]).find(x=>x.codigo===codigo);
  const ctx=contextoCompetencia(codigo||'SEM CONTRATO',mes,ano);
  if(!forcarNovo){
   const arrExistentes=faturas.filter(f=>(f.contrato||'SEM CONTRATO').trim()===(codigo||'SEM CONTRATO')&&Number(String(f.competencia||'').slice(0,2)||f.mes)===mes&&Number(String(f.competencia||'').slice(-4)||f.ano)===ano);
   if(arrExistentes.length){abrirEscolhaFatura(arrExistentes,td);return;}
   retornoEscolha=null;
  }else{retornoEscolha=ctx;}
  $('cad-edicao-contexto').hidden=true;$('cadastro-fatura-id').value='';$('cad-mes').value=mes;$('cad-ano').value=ano;$('cad-contrato').value=codigo;$('cad-context-contrato').hidden=false;$('cad-contrato-select').hidden=true;$('cad-context-competencia').hidden=false;$('cad-competencia-selects').hidden=true;
  $('cad-fornecedor').value=fornecedor;
  $('cad-context-contrato').textContent=[codigo||'Sem categoria/contrato',cfg?.descricao].filter(Boolean).join(' · ');
  renderFornecedorCadastro(codigo);
  renderEmpenhosFatura(codigo,fornecedor);
  $('cad-context-competencia').textContent=`${meses[mes-1]}/${ano}`;
  $('titulo-cadastro-fatura').textContent=`Cadastrar lançamento — ${meses[mes-1]}/${ano}`;
  $('cad-valor').value='';$('cad-processo').value='';$('cad-descricao').value='';
  $('msg-cadastro-fatura').textContent='';$('form-cadastro-fatura').dataset.cell='1';
  $('modal-cadastro-fatura').hidden=false;
  setTimeout(()=>$('cad-valor').focus(),30);
 }

 function fecharModalContrato(){ $('modal-vinculos-contrato').hidden=true; }
 $('fechar-vinculos-contrato').addEventListener('click',fecharModalContrato);
 $('cancelar-edicao-contrato').addEventListener('click',fecharModalContrato);
 $('modal-vinculos-contrato').addEventListener('click',e=>{if(e.target.id==='modal-vinculos-contrato')fecharModalContrato();});
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!$('modal-vinculos-contrato').hidden)fecharModalContrato();});
 function renderVinculosModalContrato(){
  const c=(configContratos.contratos||[]).find(x=>Number(x.id)===Number(contratoModalAtual));
  const vinc=(configContratos.vinculos||[]).filter(v=>Number(v.contrato_id)===Number(contratoModalAtual));
  $('contador-fornecedores-contrato').textContent=`${vinc.length} fornecedor(es)`;
  $('lista-vinculos-contrato').className='contrato-vinculo-list';
  $('lista-vinculos-contrato').innerHTML=vinc.length?vinc.map(v=>`<div class="contrato-vinculo-item"><div><strong>${esc(v.fornecedor_nome||v.fornecedor_codigo)}</strong><small>${esc(v.fornecedor_codigo)}</small></div><button type="button" class="fatura-btn-secondary" data-remover-vinculo-modal="${v.id}">Remover</button></div>`).join(''):'<p class="fatura-modal-meta">Nenhum fornecedor vinculado a este contrato.</p>';
  const opts=(configContratos.fornecedores||[]).filter(f=>!vinc.some(v=>String(v.fornecedor_codigo)===String(f.codigo)));
  $('selecionar-fornecedor-contrato').innerHTML='<option value="">Selecione um fornecedor...</option>'+opts.map(f=>`<option value="${esc(f.codigo)}">${esc(f.nome)} — ${esc(f.codigo)}</option>`).join('');
  $('salvar-vinculo-contrato').disabled=!opts.length;
  if(!opts.length)$('msg-vinculos-contrato').textContent='Todos os fornecedores disponíveis já estão vinculados.';
 }
 function renderEmpenhosModalContrato(){
  const c=(configContratos.contratos||[]).find(x=>Number(x.id)===Number(contratoModalAtual));if(!c)return;
  const vinculados=(configContratos.empenhos||[]).filter(e=>Number(e.contrato_id)===Number(c.id));
  $('contador-empenhos-contrato').textContent=`${vinculados.length} empenho(s)`;
  $('lista-empenhos-contrato').innerHTML=vinculados.length?vinculados.map(e=>`<div class="contrato-empenho-item"><span><strong>${esc(e.numero)}</strong> · ${esc(e.fornecedor_nome)} · ${fmt(e.valor)} <small>${esc(e.data||'')}</small></span><button type="button" class="fatura-btn-secondary" data-remover-empenho="${e.id}">Remover</button></div>`).join(''):'<p class="fatura-modal-meta">Nenhum empenho vinculado.</p>';
  const fornecedores=fornecedoresDoContrato(c.codigo);$('filtro-fornecedor-empenho').innerHTML='<option value="">Selecione o fornecedor...</option>'+fornecedores.map(f=>`<option value="${esc(f.codigo)}">${esc(f.nome)} — ${esc(f.codigo)}</option>`).join('');
  atualizarOpcoesEmpenhosContrato();
  const refs=(configContratos.referencias||[]).filter(r=>Number(r.contrato_id)===Number(c.id)).sort((a,b)=>b.exercicio-a.exercicio);
  $('lista-referencias-contrato').innerHTML=refs.map(r=>`<div class="contrato-ref-item"><strong>${r.exercicio}</strong> · ${r.criterio==='fixo'?'Valor fixo':r.criterio==='ultima_fatura'?'Última fatura real':r.criterio==='media_exercicio'?'Média do exercício':'Média dos últimos 12 meses'} · <strong>${fmt(r.valor)}</strong>${r.meses_considerados?` · ${r.meses_considerados} mês(es) considerados`:''}</div>`).join('')||'<p class="fatura-modal-meta">Nenhum valor de referência cadastrado.</p>';
 }
 async function atualizarOpcoesEmpenhosContrato(){
  const c=(configContratos.contratos||[]).find(x=>Number(x.id)===Number(contratoModalAtual));if(!c)return;
  const fornecedor=$('filtro-fornecedor-empenho').value,sel=$('selecionar-empenho-contrato');$('salvar-vinculo-empenho').disabled=true;
  if(!fornecedor){sel.innerHTML='<option value="">Selecione primeiro o fornecedor...</option>';return;}
  sel.innerHTML='<option value="">Carregando empenhos...</option>';
  try{const r=await fetch(`/api/configuracoes/contratos/${c.id}/empenhos-disponiveis?campus=${encodeURIComponent(campus())}&fornecedor_codigo=${encodeURIComponent(fornecedor)}`);const d=await r.json();if(!r.ok)throw Error(d.erro||'Falha ao consultar empenhos');const docs=d.empenhos||[];sel.innerHTML='<option value="">Selecione um empenho...</option>'+docs.map(e=>`<option value="${esc(e.empenho_codigo)}">${esc(e.numero)} · ${fmt(e.valor)} · ${esc(e.data||'')}</option>`).join('');if(!docs.length)sel.innerHTML='<option value="">Nenhum empenho disponível para este fornecedor</option>';$('salvar-vinculo-empenho').disabled=!docs.length;}catch(err){sel.innerHTML=`<option value="">${esc(err.message)}</option>`;}
 }
 async function atualizarConfigContratoModal(){const rc=await fetch('/api/configuracoes/contratos?campus='+encodeURIComponent(campus()));const cfg=await rc.json();if(!rc.ok)throw Error(cfg.erro||'Falha ao atualizar contrato');configContratos=cfg;renderVinculosModalContrato();renderEmpenhosModalContrato();}
 function atualizarLinhaContratoNaMatriz(codigo){
  const linha=[...$('linhas-faturas').querySelectorAll('tr[data-sort-contrato]')].find(tr=>tr.dataset.sortContrato===codigo);
  if(!linha)return;
  const contrato=(configContratos.contratos||[]).find(c=>String(c.codigo)===String(codigo));
  const nomes=[...new Set(fornecedoresDoContrato(codigo).map(x=>x.nome).filter(Boolean))];
  linha.dataset.tipoContrato=contrato?.tipo_contrato||'';
  linha.querySelector('.fornecedores-contrato-matriz')?.replaceChildren(document.createTextNode(nomes.length?nomes.join(' · '):'Nenhum fornecedor vinculado'));
  aplicarFiltrosMatriz();
  ordenarLinhasMatriz();
 }
 async function abrirVinculosContrato(codigo){
  const c=(configContratos.contratos||[]).find(x=>x.codigo===codigo);
  if(!c){$('msg-vinculos-contrato').textContent='Contrato não encontrado na configuração. Atualize a página e tente novamente.';return;}
  contratoModalAtual=c.id;
  $('titulo-vinculos-contrato').textContent='Editar contrato — '+c.codigo;
  $('editar-codigo-contrato').value=c.codigo||'';$('editar-numero-contrato').value=c.numero_contrato||'';
  $('editar-tipo-contrato').innerHTML='<option value="">Não informado</option>'+(configContratos.tipos_contrato||[]).map(t=>`<option value="${esc(t)}">${esc(t)}</option>`).join('');$('editar-tipo-contrato').value=c.tipo_contrato||'';$('editar-mes-renovacao').value=c.mes_renovacao||'';$('editar-reajuste-percentual').value=c.reajuste_percentual??5;$('editar-cor-contrato').value=c.cor||'#DCEAFE';
  $('editar-descricao-contrato').value=c.descricao||'';$('msg-vinculos-contrato').textContent='';
  $('referencia-exercicio').value=String(new Date().getFullYear());$('referencia-criterio').value='media_12_meses';$('referencia-valor-wrap').hidden=true;
  renderVinculosModalContrato();renderEmpenhosModalContrato();$('modal-vinculos-contrato').hidden=false;
 }
 $('salvar-edicao-contrato').addEventListener('click',async()=>{
  if(!contratoModalAtual)return;const b=$('salvar-edicao-contrato');b.disabled=true;$('msg-vinculos-contrato').textContent='Salvando alterações...';
  try{const r=await fetch(`/api/configuracoes/contratos/${contratoModalAtual}?campus=${encodeURIComponent(campus())}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({numero_contrato:$('editar-numero-contrato').value,tipo_contrato:$('editar-tipo-contrato').value,mes_renovacao:$('editar-mes-renovacao').value,reajuste_percentual:$('editar-reajuste-percentual').value,cor:$('editar-cor-contrato').value,descricao:$('editar-descricao-contrato').value})});const d=await r.json();if(!r.ok)throw Error(d.erro||'Não foi possível atualizar o contrato');
   const codigo=(configContratos.contratos||[]).find(c=>Number(c.id)===Number(contratoModalAtual))?.codigo||$('editar-codigo-contrato').value;
   await atualizarConfigContratoModal();atualizarLinhaContratoNaMatriz(codigo);fecharModalContrato();
  }catch(err){$('msg-vinculos-contrato').textContent=err.message;}finally{b.disabled=false;}
 });
 $('salvar-vinculo-contrato').addEventListener('click',async()=>{
  const fornecedor_codigo=$('selecionar-fornecedor-contrato').value;if(!fornecedor_codigo)return;
  const b=$('salvar-vinculo-contrato');b.disabled=true;$('msg-vinculos-contrato').textContent='Associando fornecedor...';
  try{const r=await fetch('/api/configuracoes/contratos/vinculos?campus='+encodeURIComponent(campus()),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({fornecedor_codigo,contrato_id:Number(contratoModalAtual)})});const d=await r.json();if(!r.ok)throw Error(d.erro||'Falha ao associar fornecedor');
   await atualizarConfigContratoModal();$('msg-vinculos-contrato').textContent=`Fornecedor associado. ${Number(d.empenhos_vinculados||0)} empenho(s) vinculado(s) automaticamente.`;carregar();
  }catch(err){$('msg-vinculos-contrato').textContent=err.message;}finally{b.disabled=false;}
 });
 $('filtro-fornecedor-empenho').addEventListener('change',atualizarOpcoesEmpenhosContrato);
 $('salvar-vinculo-empenho').addEventListener('click',async()=>{const empenho_codigo=$('selecionar-empenho-contrato').value;if(!empenho_codigo)return;const b=$('salvar-vinculo-empenho');b.disabled=true;$('msg-vinculos-contrato').textContent='Vinculando empenho...';try{const r=await fetch('/api/configuracoes/contratos/empenhos?campus='+encodeURIComponent(campus()),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({contrato_id:Number(contratoModalAtual),empenho_codigo})});const d=await r.json();if(!r.ok)throw Error(d.erro||'Falha ao vincular empenho');await atualizarConfigContratoModal();$('msg-vinculos-contrato').textContent='Empenho vinculado ao contrato.';carregar();}catch(err){$('msg-vinculos-contrato').textContent=err.message;}finally{b.disabled=false;}});
 $('lista-empenhos-contrato').addEventListener('click',async e=>{const b=e.target.closest('[data-remover-empenho]');if(!b)return;if(!confirm('Remover o vínculo deste empenho com o contrato?'))return;b.disabled=true;try{const r=await fetch(`/api/configuracoes/contratos/empenhos/${b.dataset.removerEmpenho}?campus=${encodeURIComponent(campus())}`,{method:'DELETE'});const d=await r.json();if(!r.ok)throw Error(d.erro||'Falha ao remover empenho');await atualizarConfigContratoModal();$('msg-vinculos-contrato').textContent='Vínculo de empenho removido.';carregar();}catch(err){$('msg-vinculos-contrato').textContent=err.message;b.disabled=false;}});
 $('referencia-criterio').addEventListener('change',()=>$('referencia-valor-wrap').hidden=$('referencia-criterio').value!=='fixo');
 $('salvar-referencia-contrato').addEventListener('click',async()=>{const criterio=$('referencia-criterio').value,valor=$('referencia-valor').value;const b=$('salvar-referencia-contrato');b.disabled=true;try{const r=await fetch(`/api/configuracoes/contratos/${contratoModalAtual}/referencias?campus=${encodeURIComponent(campus())}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({exercicio:$('referencia-exercicio').value,criterio,valor})});const d=await r.json();if(!r.ok)throw Error(d.erro||'Falha ao salvar valor de referência');await atualizarConfigContratoModal();const matrizScroll=document.querySelector('.faturas-scroll');const scrollLeft=matrizScroll?.scrollLeft||0;const scrollTop=matrizScroll?.scrollTop||0;await carregar();if(matrizScroll){matrizScroll.scrollLeft=scrollLeft;matrizScroll.scrollTop=scrollTop;}$('msg-vinculos-contrato').textContent=`Referência de ${d.exercicio} salva: ${fmt(d.valor)}. Projeções e totais atualizados.`;}catch(err){$('msg-vinculos-contrato').textContent=err.message;}finally{b.disabled=false;}});
 $('cad-edit-contrato').addEventListener('change',()=>renderEmpenhosFatura($('cad-edit-contrato').value,$('cad-edit-fornecedor').value,$('cad-empenho').value));
 $('cad-edit-fornecedor').addEventListener('change',()=>renderEmpenhosFatura($('cad-edit-contrato').value,$('cad-edit-fornecedor').value,$('cad-empenho').value));
 $('lista-vinculos-contrato').addEventListener('click',async e=>{
  const b=e.target.closest('[data-remover-vinculo-modal]');if(!b)return;if(!confirm('Remover este fornecedor do contrato?'))return;b.disabled=true;
  try{const r=await fetch(`/api/configuracoes/contratos/vinculos/${b.dataset.removerVinculoModal}?campus=${encodeURIComponent(campus())}`,{method:'DELETE'});const d=await r.json();if(!r.ok)throw Error(d.erro||'Falha ao remover vínculo');await atualizarConfigContratoModal();$('msg-vinculos-contrato').textContent='Vínculo removido.';carregar();}catch(err){$('msg-vinculos-contrato').textContent=err.message;b.disabled=false;}
 });
 $('linhas-faturas').addEventListener('click',e=>{
  const link=e.target.closest('.link-contrato-faturas');
  if(link){abrirVinculosContrato(link.dataset.contrato);return;}
  const td=e.target.closest('td[data-contrato]');if(td)abrirCadastroCelula(td);
 });
 function abrirEscolhaFatura(arr,td){
  const codigo=td?.dataset?.contrato||arr[0]?.contrato||'SEM CONTRATO';
  const mes=Number(td?.dataset?.mes)||Number(String(arr[0]?.competencia||'').slice(0,2))||1;
  const ano=Number(String(arr[0]?.competencia||'').slice(-4))||Number($('ano-faturas').value);
  retornoEscolha=contextoCompetencia(codigo,mes,ano);
  $('meta-escolher-fatura').textContent=`Contrato: ${codigo} · Competência: ${String(mes).padStart(2,'0')}/${ano}`;
  $('opcoes-escolher-fatura').innerHTML=`<button type="button" id="adicionar-outra-fatura" class="fatura-btn-primary" style="width:100%;margin-bottom:12px">＋ Adicionar lançamento nesta competência</button>`+
   arr.map((f,i)=>{const alocado=Number(f.total_pago_calculado??(f.pagamentos||[]).reduce((sum,p)=>sum+Number(p.total||0),0)),valor=Number(f.valor_fatura||0),manual=!!f.pagamento_manual,pago=manual?valor:alocado,pct=valor>0?Math.min(100,pago/valor*100):0,saldo=Math.max(0,valor-pago),completa=valor>0&&pago>=valor-0.009;const pagamentosFatura=f.pagamentos||[],temVinculo=Number(f.pagamentos_quantidade||0)>0||pagamentosFatura.length>0,temVinculoAutomatico=(f.pagamentos_automaticos||[]).length>0;const resumo=manual?`Baixa manual · PAGA · ${fmt(valor)} registrado`:completa?`PAGA · ${fmt(pago)} de ${fmt(valor)} registrado`:`${Math.round(pct)}% pago · ${fmt(pago)} de ${fmt(valor)} · Saldo ${fmt(saldo)}`;return `<article class="fatura-entry-card ${manual?'fatura-entry-manual-paga':''}"><div class="fatura-entry-main">${f.processo&&f.processo!=='Não informado'?`<a class="fatura-processo-link" href="https://suap.ifrn.edu.br/admin/processo_eletronico/processo/?q=${encodeURIComponent(f.processo)}" target="_blank" rel="noopener noreferrer" title="Abrir pesquisa deste processo no SUAP">${esc(f.processo)}</a>`:`<strong>Sem número de processo</strong>`}${temVinculo?`<div class="fatura-entry-vinculos">${iconeVinculoSiafi}${temVinculoAutomatico?iconeVinculoAutomatico:''}<small>${temVinculoAutomatico?'Pagamento vinculado automaticamente':'Pagamento vinculado ao SIAFI'}</small></div>`:''}<span>${esc(f.fornecedor||'Fornecedor não informado')} · ${fmt(valor)}</span><div class="fatura-entry-progress" title="${manual?'Pagamento integral registrado manualmente':`Vinculado: ${fmt(alocado)} · Saldo: ${fmt(saldo)}`}"><div><span style="width:${pct}%"></span></div><small>${resumo}</small></div><small>${esc(f.descricao||'')} · ${esc(f.competencia||'')}${f.empenho?` · Empenho ${esc(f.empenho)}`:''}</small><small style="color:#66756d">Origem: ${esc(f.origem_registro||'Cadastro sem origem classificada')}${f.situacao_identificacao_processo?` · Processo: ${esc(f.situacao_identificacao_processo)}`:''}</small>${f.possivel_duplicidade?`<small style="color:#9a6700;font-weight:700" title="${esc(f.alerta_duplicidade||'')}" >Possível duplicidade entre origens — conferir</small>`:''}${manual?`<small class="fatura-manual-audit">Baixa registrada em ${esc(f.pagamento_manual_em||'')} por ${esc(f.pagamento_manual_por||'usuário autenticado')}</small>`:''}</div><div class="fatura-entry-actions">${f.cadastro_id?`<button type="button" class="fatura-btn-secondary" data-editar-indice="${i}">Editar</button><button type="button" class="fatura-btn-secondary ${manual?'fatura-btn-warning':'fatura-btn-paid'}" data-toggle-pago-indice="${i}" title="${manual?'Desfazer a baixa manual':'Registrar quitação integral sem documento SIAFI'}">${manual?'Desfazer pago':'Pago'}</button><button type="button" class="fatura-btn-secondary fatura-btn-link" data-vincular-indice="${i}" title="Selecionar documentos de pagamento do SIAFI">Vincular</button><button type="button" class="fatura-btn-secondary fatura-btn-danger" data-excluir-indice="${i}" title="Excluir este lançamento">Excluir</button>`:`<button type="button" class="fatura-btn-secondary" data-indice="${i}">Consultar</button>`}</div></article>`}).join('');
  $('opcoes-escolher-fatura')._faturas=arr;$('opcoes-escolher-fatura')._cell=td;$('modal-escolher-fatura').hidden=false;
 }
 function abrirEscolhaAtualizada(ctx){
  if(!ctx)return;
  const codigo=ctx.codigo||'SEM CONTRATO';
  const arr=faturas.filter(f=>(f.contrato||'SEM CONTRATO').trim()===codigo&&Number(String(f.competencia||'').slice(0,2)||f.mes)===ctx.mes&&Number(String(f.competencia||'').slice(-4)||f.ano)===ctx.ano);
  const td={dataset:{contrato:codigo,mes:String(ctx.mes)}};
  if(arr.length)abrirEscolhaFatura(arr,td);
  else{$('modal-escolher-fatura').hidden=true;retornoEscolha=null;}
 }
 function editarCadastroFatura(f,td){
  if(!f?.cadastro_id)return;
  const codigo=td?.dataset.contrato||f.contrato||'',mes=Number(String(f.competencia||'').slice(0,2))||Number(td?.dataset.mes)||1,ano=Number(String(f.competencia||'').slice(-4))||Number($('ano-faturas').value);
  retornoEscolha=contextoCompetencia(codigo||'SEM CONTRATO',mes,ano);
  const cfg=(configContratos.contratos||[]).find(x=>x.codigo===codigo);
  $('form-cadastro-fatura').reset();$('cad-context-contrato').hidden=false;$('cad-contrato-select').hidden=true;$('cad-context-competencia').hidden=false;$('cad-competencia-selects').hidden=true;$('cad-edicao-contexto').hidden=false;$('cadastro-fatura-id').value=f.cadastro_id;
  const contratosEdit=(configContratos.contratos||[]);$('cad-edit-contrato').innerHTML=contratosEdit.map(c=>`<option value="${esc(c.codigo)}" ${c.codigo===codigo?'selected':''}>${esc(c.codigo)}</option>`).join('')+(!contratosEdit.some(c=>c.codigo===codigo)?`<option value="${esc(codigo)}" selected>${esc(codigo||'Sem contrato')}</option>`:'');
  $('cad-edit-mes').value=String(mes);$('cad-edit-ano').value=String(ano);$('cad-mes').value=mes;$('cad-ano').value=ano;$('cad-contrato').value=codigo;
  function preencherFornecedorEdicao(cod,sel=''){const xs=fornecedoresDoContrato(cod),el=$('cad-edit-fornecedor');el.innerHTML=xs.length?xs.map(x=>`<option value="${esc(x.nome)}" ${x.nome===sel?'selected':''}>${esc(x.nome)}</option>`).join(''):'<option value="">Nenhum fornecedor vinculado</option>';if(xs.length===1)el.value=xs[0].nome;$('cad-fornecedor').value=el.value||'';el.disabled=xs.length<=1;}
  preencherFornecedorEdicao(codigo,f.fornecedor||fornecedorAutomatico(codigo));renderEmpenhosFatura(codigo,f.fornecedor||fornecedorAutomatico(codigo),f.empenho_codigo||'');$('cad-edit-contrato').onchange=()=>{const cod=$('cad-edit-contrato').value;$('cad-contrato').value=cod;preencherFornecedorEdicao(cod,fornecedorAutomatico(cod));renderEmpenhosFatura(cod,$('cad-edit-fornecedor').value,'');};$('cad-edit-fornecedor').onchange=()=>{$('cad-fornecedor').value=$('cad-edit-fornecedor').value;renderEmpenhosFatura($('cad-edit-contrato').value,$('cad-edit-fornecedor').value,$('cad-empenho').value);};$('cad-edit-mes').onchange=()=>{$('cad-mes').value=$('cad-edit-mes').value;};$('cad-edit-ano').oninput=()=>{$('cad-ano').value=$('cad-edit-ano').value;};
  $('cad-fornecedor').value=f.fornecedor||fornecedorAutomatico(codigo);$('cad-context-contrato').textContent=[codigo||'Sem categoria/contrato',cfg?.descricao].filter(Boolean).join(' · ');renderFornecedorCadastro(codigo,f.fornecedor||'');$('cad-context-competencia').textContent=`${meses[mes-1]}/${ano}`;
  $('titulo-cadastro-fatura').textContent=`Editar lançamento — ${meses[mes-1]}/${ano}`;
  $('cad-valor').value=Number(f.valor_fatura||0).toLocaleString('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:2});
  $('cad-processo').value=f.processo==='Não informado'?'':(f.processo||'');$('cad-descricao').value=f.descricao||'';
  $('msg-cadastro-fatura').textContent='';$('form-cadastro-fatura').dataset.cell='1';
  $('modal-cadastro-fatura').hidden=false;
  setTimeout(()=>$('cad-valor').focus(),30);
 }
 $('opcoes-escolher-fatura').addEventListener('click',async e=>{
  // currentTarget deixa de estar disponível após await; capture a lista/célula antes da requisição.
  const container=e.currentTarget,lista=container._faturas||[],celula=container._cell;
  const excluir=e.target.closest('[data-excluir-indice]');
  if(excluir){
    const f=lista[Number(excluir.dataset.excluirIndice)];if(!f?.cadastro_id)return;
    const detalhe=Number(f.pagamentos_quantidade||0)>0?' Este lançamento possui pagamentos vinculados ao SIAFI.':(f.pagamento_manual?' Este lançamento possui baixa manual registrada.':'');
    if(!confirm(`Confirma excluir o lançamento ${f.processo||'(sem processo)'} no valor de ${fmt(f.valor_fatura)}?${detalhe}\\n\\nA exclusão não poderá ser desfeita.`))return;
    excluir.disabled=true;
    try{
      const r=await fetch(`/api/faturas/${f.cadastro_id}?campus=${campus()}`,{method:'DELETE'});
      const d=await r.json();if(!r.ok)throw Error(d.erro||'Não foi possível excluir o lançamento.');
      const contexto=retornoEscolha||{codigo:(f.contrato||'SEM CONTRATO').trim(),mes:Number(String(f.competencia||'').slice(0,2))||1,ano:Number(String(f.competencia||'').slice(-4))||Number($('ano-faturas').value)};
      // Atualiza o estado local imediatamente; não consulta nem reconstrói a tabela inteira.
      faturas=faturas.filter(x=>Number(x.cadastro_id)!==Number(f.cadastro_id));
      container._faturas=faturas.filter(x=>(x.contrato||'SEM CONTRATO').trim()===contexto.codigo&&Number(String(x.competencia||'').slice(0,2)||x.mes)===contexto.mes&&Number(String(x.competencia||'').slice(-4)||x.ano)===contexto.ano);
      atualizarCelulaMatriz(contexto,true);
      abrirEscolhaAtualizada(contexto);
    }catch(err){alert(err.message);excluir.disabled=false;}
    return;
  }
  const toggle=e.target.closest('[data-toggle-pago-indice]');
  if(toggle){const idx=Number(toggle.dataset.togglePagoIndice),f=lista[idx];if(!f?.cadastro_id)return;const desfazer=!!f.pagamento_manual;if(desfazer&&!confirm('Desfazer a baixa manual? Os documentos já vinculados ao SIAFI serão preservados.'))return;toggle.disabled=true;try{const r=await fetch(`/api/faturas/${f.cadastro_id}/pagamento-manual?campus=${campus()}`,{method:desfazer?'DELETE':'POST'}),d=await r.json();if(!r.ok)throw Error(d.erro||'Não foi possível atualizar a baixa');f.pagamento_manual=!!d.pagamento_manual;f.pagamento_manual_em=d.pagamento_manual_em||'';f.pagamento_manual_por=d.pagamento_manual_por||'';const comp=String(f.competencia||'');atualizarCelulaMatriz({codigo:(f.contrato||'SEM CONTRATO').trim(),mes:Number(comp.slice(0,2))||1,ano:Number(comp.slice(-4))||Number($('ano-faturas').value)});abrirEscolhaFatura(lista,celula);}catch(err){alert(err.message);toggle.disabled=false;}return;}
  const vincular=e.target.closest('[data-vincular-indice]');if(vincular){const f=lista[Number(vincular.dataset.vincularIndice)];if(!f?.cadastro_id)return;faturaAtual=f;const comp=String(f.competencia||'');retornoEscolha=contextoCompetencia((f.contrato||'SEM CONTRATO').trim(),Number(comp.slice(0,2))||1,Number(comp.slice(-4))||Number($('ano-faturas').value));$('modal-escolher-fatura').hidden=true;await abrirSeletorPagamentos();return;}
  if(e.target.closest('#adicionar-outra-fatura')){const td=celula;if(td)abrirCadastroCelula(td,true);return;}
  const edit=e.target.closest('button[data-editar-indice]');
  if(edit){const f=lista[Number(edit.dataset.editarIndice)];editarCadastroFatura(f,celula);return;}
  const b=e.target.closest('button[data-indice]');if(!b)return;const f=lista[Number(b.dataset.indice)];if(f){$('modal-escolher-fatura').hidden=true;retornoEscolha=null;abrirDetalheFatura(f);}
 });
 $('fechar-escolher-fatura').addEventListener('click',()=>{$('modal-escolher-fatura').hidden=true;retornoEscolha=null;});
 function fecharCadastroFatura(){ $('modal-cadastro-fatura').hidden=true;if(retornoEscolha)$('modal-escolher-fatura').hidden=false; }
 async function abrirDetalheFatura(f){
  faturaAtual=f;const codigo=String(f.codigo_fatura||'');
  $('titulo-modal-fatura').textContent=`Fatura ${f.processo||'sem processo'} — ${f.competencia||''}`;
  $('pagamentos-modal-fatura').innerHTML='<tr><td colspan="9">Carregando detalhes dos pagamentos...</td></tr>';
  $('modal-fatura').hidden=false;
  try{
   const params=new URLSearchParams({campus:campus(),ano:String(f.ano||$('ano-faturas').value),codigo_fatura:codigo,detalhes:'1'});
   const r=await fetch('/api/faturas?'+params);const d=await r.json();if(!r.ok)throw Error(d.erro||'Falha ao carregar detalhes');
   const completa=d.faturas?.[0];if(completa){f={...f,...completa};faturaAtual=f;}
  }catch(err){$('pagamentos-modal-fatura').innerHTML=`<tr><td colspan="9">${esc(err.message)}</td></tr>`;return;}
  const alocado=(f.pagamentos||[]).reduce((s,p)=>s+Number(p.total||0),0),valor=Number(f.valor_fatura||0),pago=f.pagamento_manual?valor:Number(f.total_pago_calculado??alocado),falta=Math.max(0,valor-pago),pct=valor>0?Math.min(100,pago/valor*100):0,completa=valor>0&&pago>=valor-0.009;
  $('meta-modal-fatura').textContent=`${f.fornecedor||'Fornecedor não informado'} · Contrato ${f.contrato||'não informado'}${f.empenho?` · Empenho ${f.empenho}`:''} · Valor ${fmt(f.valor_fatura)}`;
  $('descricao-modal-fatura').textContent=(f.descricao||'')+(f.pagamento_manual?`\n\nBAIXA MANUAL: registrada em ${f.pagamento_manual_em||'data não informada'} por ${f.pagamento_manual_por||'usuário autenticado'}.`:'');
  $('data-pagamento-siafi-fatura').value=f.data_pagamento_siafi||'';
  $('saldo-modal-fatura').textContent=f.pagamento_manual?`Baixa manual registrada: 100% pago · ${fmt(alocado)} efetivamente vinculado ao SIAFI de ${fmt(valor)}.`:(completa?`Fatura completa · ${fmt(pago)} de ${fmt(valor)}.`:`Pago/alocado: ${fmt(pago)} de ${fmt(valor)} · Falta pagar: ${fmt(falta)}.`);
  $('progresso-modal-fatura').title=$('saldo-modal-fatura').textContent;$('progresso-modal-fatura').innerHTML=`<div style="width:${pct}%;background:${completa?'#16803c':'#2f75c9'}"></div>`;
  $('pagamentos-modal-fatura').innerHTML=(f.pagamentos||[]).map(p=>`<tr><td>${esc(p.data)}</td><td>${esc(p.documento)}</td><td>${esc(p.empenho||'')}</td><td>${esc(p.tipo)}</td><td>${fmt(p.valor_exercicio)}</td><td>${fmt(p.valor_rp)}</td><td>${fmt(p.total)}</td><td>${esc(p.descricao)}</td><td><button type="button" class="btn-desvincular-pagamento" data-codigo="${esc(p.codigo)}">Desvincular</button></td></tr>`).join('')||'<tr><td colspan="9">Nenhum pagamento vinculado.</td></tr>';
  $('alocar-pagamento-fatura').hidden=!f.cadastro_id;
 }
 function atualizarTotalSelecionado(){const checks=[...document.querySelectorAll('#lista-pagamentos-disponiveis input[type=checkbox]:checked')];const total=checks.reduce((s,c)=>s+Number(c.dataset.total||0),0);const limite=saldoDisponivelAlocacao;$('total-selecionado-pagamentos').textContent=`Selecionado: ${fmt(total)} de saldo restante ${fmt(limite)}`;$('confirmar-selecao-pagamentos').disabled=!checks.length||total>limite+0.02;$('msg-selecao-pagamentos').textContent=total>limite+0.02?'A seleção ultrapassa a tolerância de arredondamento de R$ 0,02.':(total>limite?'Diferença de arredondamento: '+fmt(total-limite)+'. A vinculação será permitida.':'');}
 function selecionarCombinacaoDataSiafi(){
   if(!faturaAtual?.data_pagamento_siafi){$('msg-selecao-pagamentos').textContent='Informe e salve primeiro a data inicial do pagamento no SIAFI na fatura.';return;}
   const dataFim=new Date(faturaAtual.data_pagamento_siafi+'T00:00:00');dataFim.setDate(dataFim.getDate()+30);const fimISO=`${dataFim.getFullYear()}-${String(dataFim.getMonth()+1).padStart(2,'0')}-${String(dataFim.getDate()).padStart(2,'0')}`;
   const linhas=[...document.querySelectorAll('#lista-pagamentos-disponiveis tr[data-pagamento]')].filter(tr=>!tr.hidden&&tr.dataset.data>=faturaAtual.data_pagamento_siafi&&tr.dataset.data<=fimISO);
   const alvo=Math.round(saldoDisponivelAlocacao*100);const itens=linhas.map(tr=>({tr,check:tr.querySelector('input[type=checkbox]'),cent:Math.round(Number(tr.dataset.total||0)*100)})).filter(x=>x.cent>0&&!x.check.disabled);
   // Subset-sum em centavos; limita estados para manter a interface responsiva.
   let dp=new Map([[0,[]]]);for(let i=0;i<itens.length;i++){const item=itens[i];for(const [s,ids] of [...dp.entries()].sort((a,b)=>b[0]-a[0])){const ns=s+item.cent;if(ns>alvo)continue;if(!dp.has(ns)){dp.set(ns,[...ids,i]);if(ns===alvo)break;}}if(dp.has(alvo))break;if(dp.size>150000){$('msg-selecao-pagamentos').textContent='Muitos documentos para encontrar uma combinação automaticamente. Use os filtros e selecione manualmente.';return;}}
   if(!dp.has(alvo)){$('msg-selecao-pagamentos').textContent=`Não foi encontrada combinação exata para ${fmt(saldoDisponivelAlocacao)} entre ${faturaAtual.data_pagamento_siafi} e ${fimISO}. Confira os documentos e selecione manualmente.`;return;}
   document.querySelectorAll('#lista-pagamentos-disponiveis input[type=checkbox]').forEach(c=>c.checked=false);dp.get(alvo).forEach(i=>itens[i].check.checked=true);atualizarTotalSelecionado();$('msg-selecao-pagamentos').textContent='Combinação exata encontrada. Confira os documentos antes de vincular.';
 }
 function normalizarFornecedor(s){return String(s||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toUpperCase().replace(/[^A-Z0-9]/g,'');}
 function dataISO(s){const m=String(s||'').match(/(\d{2})\/(\d{2})\/(\d{4})/);return m?`${m[3]}-${m[2]}-${m[1]}`:String(s||'').slice(0,10);}
 function aplicarFiltrosPagamentos(){const modo=$('filtro-favorecido-vinculo').value, esperado=normalizarFornecedor(faturaAtual?.fornecedor||''), mes=$('filtro-mes-vinculo').value, ini=$('filtro-data-inicial-vinculo').value, fim=$('filtro-data-final-vinculo').value, min=$('filtro-valor-min-vinculo').value, max=$('filtro-valor-max-vinculo').value;let visiveis=0;document.querySelectorAll('#lista-pagamentos-disponiveis tr[data-pagamento]').forEach(tr=>{const fornecedor=normalizarFornecedor(tr.dataset.fornecedor), semInfo=!fornecedor||fornecedor.includes('SEMINFORMACAO')||fornecedor==='NAOINFORMADO'||fornecedor==='NAOIDENTIFICADO', data=tr.dataset.data, valor=Number(tr.dataset.total||0);let ok=true;if(modo==='fornecedor')ok=tr.dataset.processo==='1'||(!semInfo&&(!esperado||fornecedor===esperado||fornecedor.includes(esperado)||esperado.includes(fornecedor)));else if(modo==='sem_info')ok=semInfo;else if(modo==='outros')ok=!semInfo&&(!esperado||!(fornecedor===esperado||fornecedor.includes(esperado)||esperado.includes(fornecedor)));else if(modo==='vinculados')ok=tr.dataset.vinculado==='1'||tr.dataset.processo==='1';else if(modo==='processo')ok=tr.dataset.processo==='1';if(mes&&data.slice(5,7)!==mes)ok=false;if(ini&&data<ini)ok=false;if(fim&&data>fim)ok=false;if(min!==''&&valor<Number(min))ok=false;if(max!==''&&valor>Number(max))ok=false;tr.hidden=!ok;if(ok)visiveis++;});$('contagem-filtros-vinculo').textContent=`${visiveis} pagamento(s) exibido(s) de ${pagamentosDisponiveis.length}.`;}
 ['filtro-favorecido-vinculo','filtro-mes-vinculo','filtro-data-inicial-vinculo','filtro-data-final-vinculo','filtro-valor-min-vinculo','filtro-valor-max-vinculo'].forEach(id=>$(id).addEventListener('input',aplicarFiltrosPagamentos));
 $('limpar-filtros-vinculo').addEventListener('click',()=>{['filtro-mes-vinculo','filtro-data-inicial-vinculo','filtro-data-final-vinculo','filtro-valor-min-vinculo','filtro-valor-max-vinculo'].forEach(id=>$(id).value='');$('filtro-favorecido-vinculo').value='todos';aplicarFiltrosPagamentos();});
 async function abrirSeletorPagamentos(){if(!faturaAtual?.cadastro_id)return;const params=new URLSearchParams({campus:campus()});$('lista-pagamentos-disponiveis').innerHTML='<tr><td colspan="10">Carregando pagamentos...</td></tr>';$('modal-selecionar-pagamentos').hidden=false;try{const r=await fetch(`/api/faturas/${faturaAtual.cadastro_id}/pagamentos-disponiveis?${params}`);const d=await r.json();if(!r.ok)throw Error(d.erro||'Falha ao consultar pagamentos');pagamentosDisponiveis=d.pagamentos||[];saldoDisponivelAlocacao=Number(d.saldo_disponivel||0);const destaFatura=d.pagamentos_vinculados_esta_fatura||[];$('secao-pagamentos-vinculados-fatura').hidden=!destaFatura.length;$('lista-pagamentos-vinculados-fatura').innerHTML=destaFatura.map(p=>`<tr><td>${esc(p.data)}</td><td><span>${esc(p.documento)}</span><button type="button" class="pagamento-info-btn" data-tooltip="${esc(p.descricao||'Descrição não informada pelo SIAFI')}" aria-label="Consultar descrição completa do pagamento ${esc(p.documento)}" title="Consultar descrição completa">i</button></td><td>${esc(p.fornecedor||'Não informado')}</td><td>${fmt(p.valor_exercicio)}</td><td>${fmt(p.valor_rp)}</td><td><strong>${fmt(p.total)}</strong>${p.valor_por_referencia_documento?'<small style="display:block;color:#8a5b00">Valor do documento; impactos zerados</small>':''}</td><td><button type="button" class="btn-desvincular-desta-fatura" data-codigo="${esc(p.codigo)}">Desvincular</button></td></tr>`).join('');const jaVinculados=d.pagamentos_vinculados_outras_faturas||[];$('secao-pagamentos-ja-vinculados').hidden=!jaVinculados.length;$('lista-pagamentos-ja-vinculados').innerHTML=jaVinculados.map(p=>`<tr><td>${esc(p.data)}</td><td>${esc(p.documento)}</td><td>${esc(p.fornecedor||'Não informado')}</td><td>${fmt(p.total)}${p.valor_por_referencia_documento?'<small style="display:block;color:#8a5b00">Valor do documento; impactos zerados</small>':''}</td><td>${esc(p.fornecedor_fatura||'')} · ${esc(p.competencia_fatura||'')} · Processo ${esc(p.processo_fatura||'não informado')} · Contrato ${esc(p.contrato_fatura||'não informado')}</td><td><button type="button" class="btn-desvincular-outra-fatura" data-fatura-id="${p.fatura_id}" data-codigo="${esc(p.codigo)}">Desvincular deste vínculo</button></td></tr>`).join('');$('resumo-selecao-pagamentos').textContent=`Fornecedor: ${d.fornecedor||'não informado'} · Competência: ${d.competencia} · Fatura: ${fmt(d.valor_fatura)} · Já alocado: ${fmt(d.total_ja_alocado||0)} · Saldo: ${fmt(saldoDisponivelAlocacao)}`;$('filtro-favorecido-vinculo').value=d.criterio_busca==='fornecedor'?'fornecedor':(d.criterio_busca==='contrato'?'vinculados':'todos');['filtro-mes-vinculo','filtro-data-inicial-vinculo','filtro-data-final-vinculo','filtro-valor-min-vinculo','filtro-valor-max-vinculo'].forEach(id=>$(id).value='');if(faturaAtual.data_pagamento_siafi){$('filtro-data-inicial-vinculo').value=faturaAtual.data_pagamento_siafi;const fimBusca=new Date(faturaAtual.data_pagamento_siafi+'T00:00:00');fimBusca.setDate(fimBusca.getDate()+30);$('filtro-data-final-vinculo').value=`${fimBusca.getFullYear()}-${String(fimBusca.getMonth()+1).padStart(2,'0')}-${String(fimBusca.getDate()).padStart(2,'0')}`;}$('fornecedores-vinculados-pagamento').innerHTML=`<strong>Filtro inicial:</strong> ${d.criterio_busca==='fornecedor'?'pagamentos do fornecedor da fatura':(d.criterio_busca==='contrato'?'pagamentos de fornecedores vinculados ao contrato':'todos os pagamentos elegíveis, pois não houve correspondência por fornecedor')}<br><strong>Processo:</strong> ${esc(d.processo||'Não informado')} · <strong>Correspondências exatas:</strong> ${pagamentosDisponiveis.filter(p=>p.corresponde_processo).length}. Essas correspondências já vêm selecionadas.`;$('lista-pagamentos-disponiveis').innerHTML=pagamentosDisponiveis.length?pagamentosDisponiveis.map(p=>`<tr data-pagamento="1" data-fornecedor="${esc(p.fornecedor||'SEM INFORMACAO')}" data-data="${esc(dataISO(p.data))}" data-total="${Number(p.total)||0}" data-processo="${p.corresponde_processo?'1':'0'}" data-vinculado="${p.contrato_compativel?'1':'0'}" style="${p.corresponde_processo?'background:#eaf7ee':''}"><td><input type="checkbox" value="${esc(p.codigo)}" data-total="${Number(p.total)||0}" ${p.corresponde_processo?'data-sugestao-processo="1"':''}></td><td>${esc(p.data)}</td><td>${esc(p.documento)}</td><td>${esc(p.tipo_documento||'OB/Ordem de pagamento')}</td><td>${esc(p.fornecedor||'SEM INFORMACAO')}</td><td>${fmt(p.valor_exercicio)}</td><td>${fmt(p.valor_rp)}</td><td>${fmt(p.total)}${p.valor_por_referencia_documento?'<small style="display:block;color:#8a5b00">Valor do documento; impactos zerados</small>':''}</td><td>${p.corresponde_processo?'<strong style="color:#16743b">Processo identificado</strong>':'—'}</td><td title="${esc(p.descricao)}">${esc(p.descricao)}</td></tr>`).join(''):'<tr><td colspan="10">Nenhum pagamento elegível encontrado para este fornecedor após a competência da fatura.</td></tr>';aplicarFiltrosPagamentos();let restante=saldoDisponivelAlocacao, marcados=0;for(const c of document.querySelectorAll('#lista-pagamentos-disponiveis input[data-sugestao-processo="1"]')){const v=Number(c.dataset.total||0);if(v>0&&v<=restante+0.02){c.checked=true;restante=Math.max(0,restante-v);marcados++;}}atualizarTotalSelecionado();$('msg-selecao-pagamentos').textContent=marcados?`${marcados} pagamento(s) com o número exato do processo já selecionado(s). Confira e confirme a vinculação.`:'Nenhum pagamento com o número exato do processo foi encontrado nesta lista.';}catch(err){$('lista-pagamentos-disponiveis').innerHTML=`<tr><td colspan="10">${esc(err.message)}</td></tr>`;}}
 $('salvar-data-pagamento-siafi').addEventListener('click',async()=>{if(!faturaAtual?.cadastro_id)return;try{const r=await fetch(`/api/faturas/${faturaAtual.cadastro_id}/data-pagamento-siafi?campus=${campus()}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({data_pagamento_siafi:$('data-pagamento-siafi-fatura').value})});const d=await r.json();if(!r.ok)throw Error(d.erro||'Não foi possível salvar a data');await carregar();const atual=faturas.find(x=>x.cadastro_id===faturaAtual.cadastro_id);if(atual)abrirDetalheFatura(atual);alert(d.data_pagamento_siafi?'Data do pagamento SIAFI salva.':'Data do pagamento SIAFI removida.');}catch(err){alert(err.message);}});
 $('lista-pagamentos-vinculados-fatura').addEventListener('click',async e=>{const b=e.target.closest('.btn-desvincular-desta-fatura');if(!b||!faturaAtual?.cadastro_id)return;const codigo=b.dataset.codigo;if(!confirm(`Desvincular o pagamento ${codigo} desta fatura? O documento continuará registrado no SIAFI e ficará disponível para nova vinculação.`))return;b.disabled=true;try{const r=await fetch(`/api/faturas/${faturaAtual.cadastro_id}/desalocar-pagamento?campus=${campus()}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({codigo_pagamento:codigo})});const d=await r.json();if(!r.ok)throw Error(d.erro||'Não foi possível desvincular');await abrirSeletorPagamentos();}catch(err){alert(err.message);b.disabled=false;}});
 $('lista-pagamentos-ja-vinculados').addEventListener('click',async e=>{const b=e.target.closest('.btn-desvincular-outra-fatura');if(!b)return;const id=b.dataset.faturaId,codigo=b.dataset.codigo;if(!confirm(`Desvincular o pagamento ${codigo} da outra fatura? Ele ficará disponível para vinculação correta.`))return;b.disabled=true;try{const r=await fetch(`/api/faturas/${id}/desalocar-pagamento?campus=${campus()}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({codigo_pagamento:codigo})});const d=await r.json();if(!r.ok)throw Error(d.erro||'Não foi possível desvincular');await abrirSeletorPagamentos();}catch(err){alert(err.message);b.disabled=false;}});
 $('alocar-pagamento-fatura').addEventListener('click',abrirSeletorPagamentos);$('fechar-selecao-pagamentos').addEventListener('click',()=>{ $('modal-selecionar-pagamentos').hidden=true;if(retornoEscolha)abrirEscolhaAtualizada(retornoEscolha); });$('lista-pagamentos-disponiveis').addEventListener('change',atualizarTotalSelecionado);
 $('confirmar-selecao-pagamentos').addEventListener('click',async()=>{if(!faturaAtual?.cadastro_id)return;const codigos=[...document.querySelectorAll('#lista-pagamentos-disponiveis input[type=checkbox]:checked')].map(x=>x.value);try{const r=await fetch(`/api/faturas/${faturaAtual.cadastro_id}/alocar-pagamento?campus=${campus()}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({codigos_pagamento:codigos})});const d=await r.json();if(!r.ok)throw Error(d.erro||'Falha ao vincular pagamentos');$('msg-selecao-pagamentos').textContent=`Vinculados. Saldo da fatura: ${fmt(d.saldo_fatura)}.`;$('modal-selecionar-pagamentos').hidden=true;const contexto=retornoEscolha;await carregar();if(contexto)abrirEscolhaAtualizada(contexto);else{const atual=faturas.find(x=>x.cadastro_id===faturaAtual.cadastro_id);if(atual)abrirDetalheFatura(atual);}}catch(err){$('msg-selecao-pagamentos').textContent=err.message;}});
 $('abrir-cadastro-fatura').addEventListener('click',()=>{
  const sel=$('cad-contrato-select');sel.innerHTML='<option value="">Selecione o contrato/categoria...</option>'+(configContratos.contratos||[]).map(c=>`<option value="${esc(c.codigo)}">${esc(c.codigo)}</option>`).join('');
  $('cad-edicao-contexto').hidden=true;$('cadastro-fatura-id').value='';$('cad-mes').value=String(new Date().getMonth()+1);$('cad-ano').value=$('ano-faturas').value;$('cad-contrato').value='';$('cad-fornecedor').value='';$('cad-context-contrato').hidden=true;sel.hidden=false;$('cad-context-competencia').hidden=true;$('cad-competencia-selects').hidden=false;$('cad-mes-select').value=String(new Date().getMonth()+1);
  $('cad-context-fornecedor').innerHTML='<span>Selecione o contrato para carregar os fornecedores.</span>';renderEmpenhosFatura('');sel.onchange=()=>{$('cad-contrato').value=sel.value;renderFornecedorCadastro(sel.value);renderEmpenhosFatura(sel.value,$('cad-fornecedor').value);};$('cad-mes-select').onchange=()=>{$('cad-mes').value=$('cad-mes-select').value;$('titulo-cadastro-fatura').textContent=`Cadastrar lançamento — ${meses[Number($('cad-mes-select').value)-1]}/${$('ano-faturas').value}`;};$('cad-mes').value=$('cad-mes-select').value;$('cad-context-competencia').textContent='';$('titulo-cadastro-fatura').textContent='Cadastrar lançamento';$('cad-valor').value='';$('cad-processo').value='';$('cad-descricao').value='';$('msg-cadastro-fatura').textContent='';$('form-cadastro-fatura').dataset.cell='0';retornoEscolha=null;$('modal-cadastro-fatura').hidden=false;setTimeout(()=>$('cad-valor').focus(),30);
 });
 $('atualizar-vinculacao-faturas').addEventListener('click',async()=>{
  const botao=$('atualizar-vinculacao-faturas'),ano=Number($('ano-faturas').value);
  if(!confirm(`Atualizar os vínculos das faturas de ${ano}? O sistema procurará o número do processo e também pagamentos tributários complementares (ISS/INSS/IR) que indiquem explicitamente o número da mesma nota fiscal de um pagamento já vinculado. Vínculos existentes serão preservados e casos ambíguos não serão associados automaticamente.`))return;
  botao.disabled=true;const texto=botao.textContent;botao.textContent='Atualizando...';
  try{const r=await fetch('/api/faturas/atualizar-vinculacao?campus='+encodeURIComponent(campus()),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ano})});const d=await r.json();if(!r.ok)throw Error(d.erro||'Falha ao atualizar vinculações');
   await carregar();
   alert(`Atualização concluída (${d.ano}).\nFaturas verificadas: ${d.faturas_verificadas}.\nVínculos criados: ${d.vinculos_criados}.\nVínculos complementares identificados pelo número da NF: ${d.vinculos_por_nota_fiscal||0}.\nPagamentos já vinculados: ${d.ja_vinculados}.\nConflitos para revisão: ${d.conflitos}.\nValor vinculado: ${fmt(d.valor_vinculado)}.`);
  }catch(err){alert(err.message);}finally{botao.disabled=false;botao.textContent=texto;}
 });
 $('ano-faturas').addEventListener('change',()=>{carregar();carregarIndicadoresProcessos();});

 $('cancelar-cadastro-fatura').addEventListener('click',fecharCadastroFatura);$('fechar-cadastro-fatura').addEventListener('click',fecharCadastroFatura);
 $('form-cadastro-fatura').addEventListener('submit',async e=>{e.preventDefault();if(e.currentTarget.dataset.cell==='0'&&!$('cad-contrato').value){$('msg-cadastro-fatura').textContent='Selecione o contrato/categoria para cadastrar a fatura.';return;}const data=Object.fromEntries(new FormData(e.currentTarget).entries()),id=$('cadastro-fatura-id').value;if(id&&$('cad-edicao-contexto')&&!$('cad-edicao-contexto').hidden){data.mes=$('cad-edit-mes').value;data.ano=$('cad-edit-ano').value;data.contrato=$('cad-edit-contrato').value;data.fornecedor=$('cad-edit-fornecedor').value;}data.empenho_codigo=$('cad-empenho').value||'';data.mes=data.mes||String(retornoEscolha?.mes||$('cad-mes-select')?.value||'');data.ano=data.ano||String(retornoEscolha?.ano||$('ano-faturas').value);data.contrato=data.contrato||retornoEscolha?.codigo||'';if(!(id&&$('cad-edicao-contexto')&&!$('cad-edicao-contexto').hidden))data.fornecedor=$('cad-fornecedor').value||data.fornecedor||'';try{const r=await fetch(id?`/api/faturas/${id}?campus=${campus()}`:'/api/faturas/cadastrar?campus='+campus(),{method:id?'PUT':'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});const resposta=await r.text();let d={};try{d=resposta?JSON.parse(resposta):{};}catch(_){const trecho=resposta.replace(/<[^>]*>/g,' ').replace(/\\s+/g,' ').trim().slice(0,240);throw Error(`O servidor retornou uma página HTML em vez de JSON (HTTP ${r.status}). ${trecho||'Verifique o log da aplicação.'}`);}if(!r.ok)throw Error(d.erro||`Falha ao salvar (HTTP ${r.status}).`);$('msg-cadastro-fatura').textContent='Processo/fatura salvo.';const contextoAnterior=retornoEscolha||null;const existente=id?faturas.find(x=>Number(x.cadastro_id)===Number(id)):null;const contextoAnteriorRegistro=existente?{codigo:existente.contrato||'SEM CONTRATO',mes:Number(existente.mes||String(existente.competencia||'').slice(0,2)),ano:Number(existente.ano||String(existente.competencia||'').slice(-4))}:contextoAnterior;const valorSalvo=(()=>{const bruto=String(data.valor??existente?.valor_fatura??0).trim();const numero=bruto.includes(',')?Number(bruto.replace(/\./g,'').replace(',','.')):Number(bruto);return Number.isFinite(numero)?numero:0;})();const saved={cadastro_id:d.id||Number(id),contrato:data.contrato||existente?.contrato||'SEM CONTRATO',competencia:`${String(data.mes).padStart(2,'0')}/${data.ano}`,mes:Number(data.mes),ano:Number(data.ano),fornecedor:data.fornecedor||existente?.fornecedor||'Não informado',processo:data.processo,descricao:data.descricao,valor_fatura:valorSalvo,empenho_codigo:data.empenho_codigo||'',pagamentos:existente?.pagamentos||[],total_pago_calculado:existente?.total_pago_calculado||0,pagamentos_quantidade:existente?.pagamentos_quantidade||0,pagamento_manual:existente?.pagamento_manual||false,pagamento_manual_em:existente?.pagamento_manual_em||'',pagamento_manual_por:existente?.pagamento_manual_por||'',origem:'manual'};if(id){const ix=faturas.findIndex(x=>Number(x.cadastro_id)===Number(id));if(ix>=0)faturas[ix]={...faturas[ix],...saved};}else faturas.push(saved);const novoContexto={codigo:saved.contrato||'SEM CONTRATO',mes:saved.mes,ano:saved.ano};$('modal-cadastro-fatura').hidden=true;$('cad-edicao-contexto').hidden=true;if(Number($('ano-faturas').value)!==saved.ano){$('ano-faturas').value=String(saved.ano);carregar();}else{if(contextoAnteriorRegistro)atualizarCelulaMatriz(contextoAnteriorRegistro);atualizarCelulaMatriz(novoContexto);}if(contextoAnterior){retornoEscolha=novoContexto;abrirEscolhaAtualizada(novoContexto);}else retornoEscolha=null;}catch(err){$('msg-cadastro-fatura').textContent=err.message;}});
 function atualizarCelulaMatriz(ctx, parcial=false){
  const codigo=ctx.codigo||'SEM CONTRATO',mes=Number(ctx.mes),ano=Number(ctx.ano);const tr=[...$('linhas-faturas').querySelectorAll('tr')].find(x=>x.dataset.sortContrato===codigo);
  if(!tr){carregar();return;}
  const td=tr.querySelector(`td[data-mes="${mes}"][data-contrato="${CSS.escape(codigo)}"]`);if(!td){carregar();return;}
  const arr=faturas.filter(f=>(f.contrato||'SEM CONTRATO')===codigo&&Number(String(f.competencia||'').slice(0,2)||f.mes)===mes&&Number(String(f.competencia||'').slice(-4)||f.ano)===ano);
  const valor=arr.reduce((a,f)=>a+Number(f.valor_fatura||0),0),pago=arr.reduce((a,f)=>a+(f.pagamento_manual?Number(f.valor_fatura||0):Number(f.total_pago_calculado??(f.pagamentos||[]).reduce((z,p)=>z+Number(p.total||0),0))),0),temVinculoSiafi=arr.some(f=>Number(f.pagamentos_quantidade||0)>0||(f.pagamentos||[]).length>0),temVinculoAutomatico=arr.some(f=>(f.pagamentos_automaticos||[]).length>0),pct=valor>0?Math.min(100,pago/valor*100):0,completa=competenciaPaga(arr);
  td.dataset.sortValor=String(valor);td.classList.toggle('fatura-cadastrada',arr.length>0);td.classList.toggle('fatura-paga-matriz',completa);const dica=completa?`Fatura(s) completa(s): ${fmt(pago)} de ${fmt(valor)}.`:`Pago/alocado: ${fmt(pago)} de ${fmt(valor)}. Falta pagar: ${fmt(Math.max(0,valor-pago))}.`;td.innerHTML=arr.length?`<span class="fatura-valor-matriz" title="${esc(fmt(valor))}">${esc(fmtMatriz(valor))}</span><small class="fatura-qtd">${arr.length} ${arr.length===1?'fatura':'faturas'}</small><div class="progresso-fatura" title="${esc(dica)}"><div style="width:${pct}%;background:${completa?'#16803c':'#2f75c9'}"></div></div><div class="fatura-percentual-linha"><small class="fatura-percentual" title="${esc(dica)}">${Math.round(pct)}%</small>${temVinculoSiafi?iconeVinculoSiafi:''}${temVinculoAutomatico?iconeVinculoAutomatico:''}</div>`:'<span style="color:#888">＋ Cadastrar</span>';
  const anoSelecionado=Number($('ano-faturas').value||ano),mesesContrato=Array.from({length:12},(_,i)=>faturas.filter(f=>(f.contrato||'SEM CONTRATO')===codigo&&Number(String(f.competencia||'').slice(0,2)||f.mes)===i+1&&Number(String(f.competencia||'').slice(-4)||f.ano)===anoSelecionado));const total=mesesContrato.flat().reduce((a,f)=>a+Number(f.valor_fatura||0),0);const estimativasContrato=construirEstimativas([{contrato:codigo,meses:mesesContrato}],anoSelecionado);const estimadoAno=mesesContrato.reduce((s,arr,i)=>s+(!arr.length?(estimativasContrato.get(`${codigo}|${i+1}`)||0):0),0);const totalCell=tr.querySelector('td:last-child');if(totalCell)totalCell.innerHTML=`<strong class="fatura-total-matriz" title="Total real das faturas cadastradas: ${esc(fmt(total))}">${esc(fmtMatriz(total))}</strong><small class="fatura-total-projetado"><span class="fatura-info-projecao" tabindex="0" role="img" aria-label="Informações sobre o valor projetado" title="Valor projetado: soma do total real das faturas cadastradas com as estimativas dos meses futuros ainda sem fatura. A estimativa usa a média dos últimos 12 meses; quando não há histórico suficiente, usa a última fatura real disponível.">i</span><span title="Real + estimado: ${esc(fmt(total+estimadoAno))}">${esc(fmt(total+estimadoAno))}</span></small>`;tr.dataset.sortTotal=String(total+estimadoAno);if(!parcial){renderTotaisMatriz();ordenarLinhasMatriz();$('resumo-faturas').textContent=`${faturas.length} processo(s)/fatura(s) carregado(s) · ${$('linhas-faturas').querySelectorAll('tr[data-sort-contrato]').length} contrato(s).`;aplicarFiltrosMatriz();}
 }

 let previewImportacao=[];
 $('abrir-modal-importacao').addEventListener('click',()=>{$('modal-importacao-faturas').hidden=false;$('dados-colados-faturas').value='';$('resumo-preview-importacao').textContent='';$('tabela-preview-importacao').innerHTML='';$('confirmar-importacao-faturas').disabled=true;previewImportacao=[];});
 $('fechar-importacao-faturas').addEventListener('click',fecharImportacao);$('cancelar-importacao-faturas').addEventListener('click',fecharImportacao);
 function fecharImportacao(){$('modal-importacao-faturas').hidden=true;}
 const normalizarCabecalhoColado=v=>String(v??'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toUpperCase().replace(/[^A-Z0-9]+/g,' ').trim();
 const interpretarTextoColado=texto=>{
   const linhas=String(texto||'').replace(/\r\n?/g,'\n').split('\n').filter(l=>l.trim()!=='');
   if(linhas.length<2)throw Error('Cole pelo menos a linha dos cabeçalhos e uma linha de dados.');
   const matriz=linhas.map(l=>l.split('\t').map(v=>v.trim()));
   const cab=matriz[0].map(normalizarCabecalhoColado);
   const aliases={processo:['PROCESSO','NUMERO PROCESSO','N PROCESSO'],descricao:['DESCRICAO','OBJETO','DESCRICAO DO PROCESSO'],mes:['MES','COMPETENCIA MES'],ano:['ANO','EXERCICIO'],contrato:['CONTRATO','CODIGO CONTRATO','COD CONTRATO'],fornecedor:['FORNECEDOR','FAVORECIDO','CREDOR'],valor:['VALOR','VALOR R','VALOR R$','VALOR DA FATURA']};
   const indices={};
   Object.entries(aliases).forEach(([campo,opcoes])=>{indices[campo]=cab.findIndex(h=>opcoes.map(normalizarCabecalhoColado).includes(h));});
   const ausentes=['mes','ano','valor'].filter(k=>indices[k]<0);
   if(ausentes.length)throw Error('Não reconheci os cabeçalhos obrigatórios: MÊS, ANO e VALOR. Copie também a linha de cabeçalhos do Excel.');
   const mesmap={JAN:1,JANEIRO:1,FEV:2,FEVEREIRO:2,MAR:3,MARCO:3,ABR:4,ABRIL:4,MAI:5,MAIO:5,JUN:6,JUNHO:6,JUL:7,JULHO:7,AGO:8,AGOSTO:8,SET:9,SETEMBRO:9,OUT:10,OUTUBRO:10,NOV:11,NOVEMBRO:11,DEZ:12,DEZEMBRO:12};
   let ignoradas=0;const registros=[];
   for(const row of matriz.slice(1)){
     try{
       const get=k=>indices[k]>=0?(row[indices[k]]??'').trim():'';
       const mesTxt=get('mes');let mes=Number(mesTxt);if(!Number.isInteger(mes)||mes<1||mes>12)mes=mesmap[normalizarCabecalhoColado(mesTxt).replace(/ /g,'')];
       const ano=Number(get('ano'));const bruto=get('valor').replace(/R\$/gi,'').replace(/\s/g,'');
       const valor=bruto.includes(',')?Number(bruto.replace(/\./g,'').replace(',','.')):Number(bruto);
       if(!mes||!Number.isInteger(ano)||ano<2000||ano>2100||!Number.isFinite(valor)||valor<0){ignoradas++;continue;}
       registros.push({processo:get('processo'),descricao:get('descricao'),contrato:get('contrato'),fornecedor:get('fornecedor'),mes,ano,valor:valor.toFixed(2)});
     }catch(_){ignoradas++;}
   }
   if(!registros.length)throw Error('Nenhuma linha válida encontrada. Confira mês, ano e valor.');
   return {registros,ignoradas};
 };
 const exibirPreviewImportacao=(registros,ignoradas=0)=>{
   previewImportacao=registros;
   previewImportacao.forEach(x=>{if(!x.fornecedor){const vinculados=fornecedoresDoContrato(x.contrato||'');if(vinculados.length===1)x.fornecedor=vinculados[0].nome;}});
   $('resumo-preview-importacao').textContent=`${previewImportacao.length} linha(s) válida(s) para conferência · ${ignoradas} linha(s) ignorada(s). Edite os campos diretamente na tabela antes de confirmar.`;
   $('tabela-preview-importacao').innerHTML=previewImportacao.length?`<table><thead><tr><th>Processo</th><th>Contrato</th><th>Fornecedor</th><th>Mês</th><th>Ano</th><th>Valor (R$)</th><th>Descrição</th></tr></thead><tbody>${previewImportacao.map((x,i)=>`<tr data-index="${i}">${['processo','contrato','fornecedor','mes','ano','valor','descricao'].map(k=>`<td><input data-field="${k}" value="${esc(x[k]??'')}"></td>`).join('')}</tr>`).join('')}</tbody></table>`:'<p>Nenhuma linha válida encontrada.</p>';
   $('confirmar-importacao-faturas').disabled=!previewImportacao.length;
 };
 $('interpretar-dados-colados').addEventListener('click',()=>{try{const d=interpretarTextoColado($('dados-colados-faturas').value);exibirPreviewImportacao(d.registros,d.ignoradas);}catch(err){previewImportacao=[];$('tabela-preview-importacao').innerHTML='';$('confirmar-importacao-faturas').disabled=true;$('resumo-preview-importacao').textContent=err.message;}});
 $('ler-planilha-faturas').addEventListener('click',async()=>{const file=$('planilha-faturas').files[0];if(!file){$('resumo-preview-importacao').textContent='Selecione uma planilha XLSX.';return;}const fd=new FormData();fd.append('arquivo',file);$('resumo-preview-importacao').textContent='Lendo planilha...';try{const r=await fetch('/api/faturas/preview-planilha?campus='+campus(),{method:'POST',body:fd});const d=await r.json();if(!r.ok)throw Error(d.erro||'Falha ao ler planilha');exibirPreviewImportacao(d.registros||[],d.ignoradas||0);}catch(err){$('resumo-preview-importacao').textContent=err.message;}});
 $('confirmar-importacao-faturas').addEventListener('click',async()=>{const registros=[...$('tabela-preview-importacao').querySelectorAll('tbody tr')].map(tr=>{const x={};tr.querySelectorAll('input').forEach(i=>x[i.dataset.field]=i.value);return x;});if(!registros.length)return;$('confirmar-importacao-faturas').disabled=true;$('resumo-preview-importacao').textContent='Gravando registros...';try{const r=await fetch('/api/faturas/importar-planilha?campus='+campus(),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({registros})});const d=await r.json();if(!r.ok)throw Error(d.erro||'Falha na importação');$('resumo-preview-importacao').textContent=`Importação concluída: ${d.inseridas} novo(s), ${d.já_existentes} já existente(s), ${d.ignoradas} ignorado(s).`;$('tabela-preview-importacao').innerHTML='';$('confirmar-importacao-faturas').disabled=true;await carregar();}catch(err){$('resumo-preview-importacao').textContent=err.message;$('confirmar-importacao-faturas').disabled=false;}});

 $('pagamentos-modal-fatura').addEventListener('click',async e=>{const b=e.target.closest('.btn-desvincular-pagamento');if(!b||!faturaAtual?.cadastro_id)return;const codigo=b.dataset.codigo;if(!confirm('Desvincular este pagamento da fatura? O documento continuará registrado no sistema e poderá ser vinculado a outra fatura.'))return;b.disabled=true;try{const r=await fetch(`/api/faturas/${faturaAtual.cadastro_id}/desalocar-pagamento?campus=${campus()}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({codigo_pagamento:codigo})});const d=await r.json();if(!r.ok)throw Error(d.erro||'Não foi possível desvincular o pagamento');await carregar();const atual=faturas.find(x=>x.cadastro_id===faturaAtual.cadastro_id);if(atual)abrirDetalheFatura(atual);else $('modal-fatura').hidden=true;}catch(err){alert(err.message);b.disabled=false;}});
 $('abrir-modal-suap').addEventListener('click',()=>{$('modal-importacao-suap').hidden=false;$('suap-status-importacao').textContent='Informe o processo e consulte os documentos disponíveis para seu usuário no SUAP.';$('suap-lista-documentos').innerHTML='';$('suap-previa-documento').innerHTML='';});
 function fecharSuapImportacao(){$('modal-importacao-suap').hidden=true;}
 $('fechar-importacao-suap').addEventListener('click',fecharSuapImportacao);$('suap-fechar-rodape').addEventListener('click',fecharSuapImportacao);
 
 const renderSuapLeitura=(payload)=>{
   const status=$('suap-status-importacao'),lista=$('suap-lista-documentos'),previa=$('suap-previa-documento');
   if(!payload||!payload.ok){status.textContent=payload?.error||'Não foi possível ler o processo no SUAP.';return;}
   const p=payload.processo||{}, meta=payload.metadados||{}, docs=Array.isArray(payload.documentos)?payload.documentos:[];
   const escHtml=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
   const fields=[['Número',p.numero],['Assunto',p.assunto],['Interessado',p.interessado],['Setor',p.setor],['Situação',p.situacao],['ID SUAP',p.id]];
   status.textContent=`Leitura concluída. ${docs.length} link(s) identificado(s) como possível(is) documento(s). Confira os dados abaixo.`;
   lista.innerHTML=`<section style="border:1px solid #dce7df;border-radius:10px;padding:12px;margin:10px 0"><h3 style="margin:0 0 8px">Dados do processo</h3><div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:8px">${fields.filter(x=>x[1]).map(([k,v])=>`<div><small style="color:#64736b">${escHtml(k)}</small><div style="font-weight:600">${escHtml(v)}</div></div>`).join('')}</div><p style="font-size:11px;margin:8px 0 0;overflow-wrap:anywhere"><a href="${escHtml(payload.url||'')}" target="_blank" rel="noopener">Abrir processo no SUAP</a></p></section>
   <section style="border:1px solid #dce7df;border-radius:10px;padding:12px;margin:10px 0"><h3 style="margin:0 0 8px">Metadados encontrados (${Object.keys(meta).length})</h3>${Object.keys(meta).length?`<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:7px">${Object.entries(meta).map(([k,v])=>`<div><small style="color:#64736b">${escHtml(k)}</small><div>${escHtml(v)}</div></div>`).join('')}</div>`:'<p>Nenhum metadado estruturado identificado.</p>'}</section>
   <section style="border:1px solid #dce7df;border-radius:10px;padding:12px;margin:10px 0"><h3 style="margin:0 0 8px">Documentos / links candidatos (${docs.length})</h3>${docs.length?`<ul style="padding-left:20px">${docs.map(d=>`<li style="margin:5px 0"><a href="${escHtml(d.url)}" target="_blank" rel="noopener">${escHtml(d.texto||d.url)}</a></li>`).join('')}</ul>`:'<p>Não foram identificados links de documentos pelos critérios iniciais. A estrutura HTML será refinada após este teste.</p>'}</section>`;
   previa.innerHTML=`<details style="margin:10px 0"><summary>Texto extraído da página (amostra)</summary><pre style="white-space:pre-wrap;max-height:260px;overflow:auto;background:#f6f8f6;padding:10px;border-radius:8px;font-size:11px">${escHtml(payload.texto||'')}</pre></details>`;
 };
 window.addEventListener('message',event=>{
   if(event.source!==window||event.origin!==location.origin||event.data?.type!=='ORCA_SUAP_IMPORT_RESULT')return;
   renderSuapLeitura(event.data.payload);
 });
 $('suap-consultar-processo').addEventListener('click',()=>{
   const raw=$('suap-numero-processo').value.trim(),status=$('suap-status-importacao');
   $('suap-lista-documentos').innerHTML='';$('suap-previa-documento').innerHTML='';
   let url;
   if(/^https:\/\/suap\.ifrn\.edu\.br\/processo_eletronico\/processo\/\d+\/?$/.test(raw)) url=raw.endsWith('/')?raw:raw+'/';
   else if(/^\d+$/.test(raw)) url=`https://suap.ifrn.edu.br/processo_eletronico/processo/${raw}/`;
   else {status.textContent='Informe o link direto no formato https://suap.ifrn.edu.br/processo_eletronico/processo/500613/ ou somente o ID numérico.';return;}
   status.textContent='Solicitando leitura à extensão ORÇA+ – Leitor SUAP...';
   window.postMessage({type:'ORCA_SUAP_IMPORT_REQUEST',url},location.origin);
   setTimeout(()=>{if(status.textContent==='Solicitando leitura à extensão ORÇA+ – Leitor SUAP...')status.textContent='A extensão não respondeu. Confirme que está instalada e ativada, recarregue esta página do ORÇA+ e tente novamente.';},5000);
 });
 $('fechar-modal-fatura').addEventListener('click',()=>$('modal-fatura').hidden=true);$('modal-fatura').addEventListener('click',e=>{if(e.target.id==='modal-fatura')e.currentTarget.hidden=true});carregar();
})();
