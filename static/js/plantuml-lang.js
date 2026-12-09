/* Définition du langage PlantUML pour l'éditeur : mots-clés, coloration, snippets.
   Ce fichier ne dépend d'aucune librairie : il est utilisé par l'adaptateur CodeMirror. */

export const MOTS_CLES = [
  "@startuml", "@enduml", "class", "abstract", "interface", "enum", "annotation", "entity", "object",
  "actor", "usecase", "rectangle", "package", "namespace", "node", "component", "database", "cloud", "folder", "frame",
  "participant", "boundary", "control", "collections", "queue", "as", "extends", "implements", "static",
  "skinparam", "title", "header", "footer", "legend", "endlegend", "note", "end note", "of", "over", "on link",
  "left to right direction", "top to bottom direction", "left", "right", "top", "bottom", "direction",
  "hide", "show", "together", "set", "namespaceSeparator", "!pragma", "!include", "!define", "!theme",
  "alt", "else", "opt", "loop", "par", "group", "activate", "deactivate", "return", "autonumber", "newpage",
  "<<include>>", "<<extend>>", "<<abstract>>", "<<interface>>", "<<entity>>",
];

const MOTS_DECLARATION = new Set([
  "class", "abstract", "interface", "enum", "annotation", "entity", "object", "actor", "usecase", "rectangle",
  "package", "namespace", "node", "component", "database", "participant", "as",
]);
const MOTS_SIMPLES = new Set(MOTS_CLES.filter(m => /^[a-z]+$/.test(m)));

/* Analyseur ligne par ligne (interface « StreamParser » de CodeMirror). */
export const analyseur = {
  name: "plantuml",
  startState() { return { commentaireBloc: false, apresDeclaration: false }; },
  token(stream, state) {
    if (state.commentaireBloc) {
      if (stream.match(/.*?'\//)) state.commentaireBloc = false; else stream.skipToEnd();
      return "comment";
    }
    if (stream.sol()) state.apresDeclaration = false;
    if (stream.eatSpace()) return null;
    if (stream.match("/'")) { state.commentaireBloc = true; return "comment"; }
    if (stream.peek() === "'") { stream.skipToEnd(); return "comment"; }
    if (stream.match(/^"(?:[^"\\]|\\.)*"?/)) return "string";
    if (stream.match(/^@(?:start|end)\w+/)) return "meta";
    if (stream.match(/^!\w+/)) return "meta";
    if (stream.match(/^<<[^>]*>>/)) return "atom";
    if (stream.match(/^(?:<\|?|\*|o(?=[-.])|#|x(?=[-.])|\+|\})?(?:-+|\.+|={2,})(?:\|?>|\*|o\b|#|x\b|\+|\{)?/)) return "operator";
    if (stream.match(/^\d+(?:\.\.(?:\d+|\*))?|^\*/)) return "number";
    if (stream.match(/^[A-Za-zÀ-ÿ_][\wÀ-ÿ]*/)) {
      const mot = stream.current();
      if (state.apresDeclaration) { state.apresDeclaration = false; return "className"; }
      if (MOTS_SIMPLES.has(mot)) { state.apresDeclaration = MOTS_DECLARATION.has(mot); return "keyword"; }
      return null;
    }
    stream.next();
    return null;
  },
  languageData: { commentTokens: { line: "'", block: { open: "/'", close: "'/" } } },
};

/* Modèles d'insertion rapide. mode : "bloc" = avant @enduml ; "ligne" = sous la ligne courante.
   `{n}` est remplacé par un numéro libre (UC1, UC2...). `[[...]]` marque le texte à sélectionner après insertion. */
export const SNIPPETS = {
  classe: { mode: "bloc", texte: "class [[NomClasse]] {\n  - attribut : String\n  + methode() : void\n}" },
  attribut: { mode: "ligne", texte: "  - [[attribut]] : String" },
  methode: { mode: "ligne", texte: "  + [[methode]]() : void" },
  association: { mode: "bloc", texte: '[[ClasseA]] "1" -- "0..*" ClasseB : label' },
  heritage: { mode: "bloc", texte: "[[ClasseFille]] --|> ClasseMere" },
  composition: { mode: "bloc", texte: '[[Tout]] "1" *-- "1..*" Partie' },
  agregation: { mode: "bloc", texte: '[[Tout]] "1" o-- "0..*" Partie' },
  acteur: { mode: "bloc", texte: 'actor "[[Acteur]]"' },
  cas: { mode: "bloc", texte: 'usecase "[[Verbe + complément]]" as UC{n}' },
  include: { mode: "bloc", texte: "[[UC1]] ..> UC2 : <<include>>" },
  extend: { mode: "bloc", texte: "[[UC2]] ..> UC1 : <<extend>>" },
};

/* Prépare un snippet : renvoie { texte (sans marqueurs), debut, fin } où debut/fin délimitent la sélection. */
export function preparerSnippet(nom, code) {
  const s = SNIPPETS[nom];
  if (!s) return null;
  let texte = s.texte;
  if (texte.includes("{n}")) {
    const numeros = [...code.matchAll(/\bas\s+UC(\d+)/g)].map(m => Number(m[1]));
    texte = texte.replace("{n}", String((numeros.length ? Math.max(...numeros) : 0) + 1));
  }
  if (nom === "include" || nom === "extend") {
    // On relie des cas existants du diagramme (derniers cas déclarés) plutôt que des noms fictifs
    const ids = [...code.matchAll(/\bas\s+(UC\d+)/g)].map(m => m[1]);
    const source = ids.length >= 2 ? (nom === "include" ? ids[ids.length - 2] : ids[ids.length - 1]) : "UC1";
    const cible = ids.length >= 2 ? (nom === "include" ? ids[ids.length - 1] : ids[0]) : "UC2";
    texte = `[[${source}]] ..> ${cible} : <<${nom}>>`;
  }
  const m = texte.match(/\[\[(.*?)\]\]/);
  const debut = m ? m.index : texte.length;
  const sans = texte.replace(/\[\[(.*?)\]\]/, "$1");
  return { mode: s.mode, texte: sans, debut, fin: debut + (m ? m[1].length : 0) };
}

/* Noms déclarés dans le code (classes, acteurs, alias de cas) : proposés dans l'autocomplétion. */
export function nomsDeclares(code) {
  const noms = new Set();
  for (const m of code.matchAll(/^\s*(?:abstract\s+class|class|interface|enum|object|entity)\s+"?([\wÀ-ÿ]+)/gm)) noms.add(m[1]);
  for (const m of code.matchAll(/\bas\s+(\w+)/g)) noms.add(m[1]);
  for (const m of code.matchAll(/^\s*actor\s+"?([^"\n]+?)"?\s*$/gm)) noms.add(`"${m[1]}"`);
  return [...noms];
}
