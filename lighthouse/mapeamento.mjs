import axe from 'axe-core';
import {defaultConfig} from '../node_modules/lighthouse/core/index.js';

const metadados = new Map();
for (const caminho of defaultConfig.audits) {
  const {default: auditoria} = await import(
    new URL(`../node_modules/lighthouse/core/audits/${caminho}.js`, import.meta.url)
  );
  metadados.set(auditoria.meta.id, auditoria.meta);
}

const regras = axe.getRules().map(regra => ({id: regra.ruleId, tags: regra.tags}));
const auditorias = defaultConfig.categories.accessibility.auditRefs.map(referencia => ({
  id: referencia.id,
  peso: referencia.weight,
  grupo: referencia.group ?? '',
  manual: metadados.get(referencia.id).scoreDisplayMode === 'manual',
}));
console.log(JSON.stringify({regras, auditorias}));
