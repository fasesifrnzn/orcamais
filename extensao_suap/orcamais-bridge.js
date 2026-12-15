(() => {
  if (window.__ORCA_SUAP_BRIDGE__) return;
  window.__ORCA_SUAP_BRIDGE__ = true;

  window.addEventListener('message', async (event) => {
    if (event.source !== window || event.origin !== location.origin || event.data?.type !== 'ORCA_SUAP_IMPORT_REQUEST') return;
    const url = String(event.data.url || '');
    if (!/^https:\/\/suap\.ifrn\.edu\.br\/processo_eletronico\/processo\/\d+\/?$/.test(url)) {
      window.postMessage({type:'ORCA_SUAP_IMPORT_RESULT',payload:{ok:false,error:'Link do SUAP inválido.'}}, location.origin);
      return;
    }
    try {
      const response = await chrome.runtime.sendMessage({type:'ORCA_OPEN_AND_READ_SUAP', url});
      if (response?.error) window.postMessage({type:'ORCA_SUAP_IMPORT_RESULT',payload:{ok:false,error:response.error}}, location.origin);
    } catch (error) {
      window.postMessage({type:'ORCA_SUAP_IMPORT_RESULT',payload:{ok:false,error:'A extensão não conseguiu iniciar a leitura. Recarregue a extensão e a página do ORÇA+. '+String(error)}}, location.origin);
    }
  });

  chrome.runtime.onMessage.addListener((message) => {
    if (message?.type === 'ORCA_SUAP_READ_RESULT') {
      window.postMessage({type:'ORCA_SUAP_IMPORT_RESULT',payload:message.payload}, location.origin);
    }
  });
})();
