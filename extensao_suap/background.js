const pending = new Map();
chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message?.type !== 'ORCA_OPEN_AND_READ_SUAP') return;
  const url = String(message.url || '');
  if (!/^https:\/\/suap\.ifrn\.edu\.br\/processo_eletronico\/processo\/\d+\/?$/.test(url)) {
    sendResponse({error:'Link do SUAP inválido.'}); return;
  }
  const sourceTabId = sender.tab?.id;
  if (!sourceTabId) { sendResponse({error:'Não foi possível identificar a aba do ORÇA+.'}); return; }
  chrome.tabs.create({url, active:true}, tab => {
    if (chrome.runtime.lastError || !tab?.id) { sendResponse({error:chrome.runtime.lastError?.message || 'Não foi possível abrir o SUAP.'}); return; }
    const timer = setTimeout(() => {
      pending.delete(tab.id);
      chrome.tabs.sendMessage(sourceTabId,{type:'ORCA_SUAP_READ_RESULT',payload:{ok:false,error:'Tempo esgotado ou sessão do SUAP não autenticada. Faça login e tente novamente.'}}).catch(()=>{});
      chrome.tabs.remove(tab.id).catch(()=>{});
    }, 30000);
    pending.set(tab.id,{sourceTabId,timer});
    sendResponse({ok:true,tabId:tab.id});
  });
  return true;
});
chrome.runtime.onMessage.addListener((message,sender)=>{
  if(message?.type!=='ORCA_SUAP_DOM_EXTRACTED'||!sender.tab?.id)return;
  const item=pending.get(sender.tab.id); if(!item)return;
  clearTimeout(item.timer); pending.delete(sender.tab.id);
  chrome.tabs.sendMessage(item.sourceTabId,{type:'ORCA_SUAP_READ_RESULT',payload:message.payload}).catch(()=>{});
  // Mantém a aba do SUAP aberta para conferência pelo usuário.
});
