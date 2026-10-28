import {Audit} from '../node_modules/lighthouse/core/index.js';

export default class ContagemDomAudit extends Audit {
  static get meta() {
    return {
      id: 'tcc-contagem-dom',
      title: 'Contagem do DOM antes e depois da avaliação',
      description: 'Registra o contexto do documento na mesma navegação da avaliação.',
      scoreDisplayMode: Audit.SCORING_MODES.INFORMATIVE,
      requiredArtifacts: ['ContagemDomAntes', 'ContagemDomDepois', 'DevtoolsLog'],
    };
  }

  static audit(artefatos) {
    return {
      score: null,
      details: {
        type: 'debugdata',
        antes: artefatos.ContagemDomAntes,
        depois: artefatos.ContagemDomDepois,
      },
    };
  }
}
