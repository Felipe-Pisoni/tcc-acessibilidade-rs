import {defaultConfig} from '../node_modules/lighthouse/core/index.js';
import {userAgents} from '../node_modules/lighthouse/core/config/constants.js';
import ContagemDom from './contagem-dom-gatherer.mjs';
import ContagemDomAudit from './contagem-dom-audit.mjs';

// O config completo preserva a ordem ao resolver os artefatos do padrão.
export default {
  ...defaultConfig,
  settings: {
    ...defaultConfig.settings,
    onlyCategories: ['accessibility', 'tcc'],
    formFactor: 'desktop',
    screenEmulation: {
      mobile: false, width: 1350, height: 940, deviceScaleFactor: 1, disabled: false,
    },
    emulatedUserAgent: userAgents.desktop,
    throttlingMethod: 'provided',
  },
  artifacts: defaultConfig.artifacts.flatMap(artefato => artefato.id === 'Accessibility' ? [
    {id: 'ContagemDomAntes', gatherer: {instance: new ContagemDom(true)}},
    artefato,
    {id: 'ContagemDomDepois', gatherer: {instance: new ContagemDom(false)}},
  ] : [artefato]),
  audits: [...defaultConfig.audits, {implementation: ContagemDomAudit}],
  categories: {
    ...defaultConfig.categories,
    tcc: {
      title: 'Contexto TCC',
      auditRefs: [{id: 'tcc-contagem-dom', weight: 0}],
    },
  },
};
