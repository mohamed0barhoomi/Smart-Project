/* Adaptateur CodeMirror 6 (chargé en local (static/vendor/codemirror) via l'import map de la page).
   Il expose la même interface que l'adaptateur « textarea » de editeur.js. */
import { EditorState } from "@codemirror/state";
import { EditorView, keymap, lineNumbers, highlightActiveLine, highlightActiveLineGutter, drawSelection } from "@codemirror/view";
import { history, historyKeymap, defaultKeymap, indentWithTab, undo, redo } from "@codemirror/commands";
import { StreamLanguage, syntaxHighlighting, HighlightStyle, bracketMatching } from "@codemirror/language";
import { autocompletion, closeBrackets, closeBracketsKeymap, completionKeymap } from "@codemirror/autocomplete";
import { setDiagnostics, lintGutter } from "@codemirror/lint";
import { tags } from "@lezer/highlight";
import { MOTS_CLES, analyseur, nomsDeclares, preparerSnippet } from "./plantuml-lang.js";

const langage = StreamLanguage.define(analyseur);

const coloration = HighlightStyle.define([
  { tag: tags.keyword, color: "var(--syn-keyword)", fontWeight: "600" },
  { tag: tags.comment, color: "var(--syn-comment)", fontStyle: "italic" },
  { tag: tags.string, color: "var(--syn-string)" },
  { tag: tags.operator, color: "var(--syn-operator)", fontWeight: "600" },
  { tag: tags.meta, color: "var(--syn-meta)", fontWeight: "600" },
  { tag: tags.className, color: "var(--syn-type)" },
  { tag: tags.atom, color: "var(--syn-meta)" },
  { tag: tags.number, color: "var(--syn-number)" },
]);

const theme = EditorView.theme({
  "&": { height: "100%", backgroundColor: "var(--surface)", color: "var(--ink)", fontSize: "13.5px" },
  "&.cm-focused": { outline: "2px solid var(--focus, var(--accent))", outlineOffset: "-2px" },
  ".cm-scroller": { fontFamily: "var(--mono)", lineHeight: "1.6", overflow: "auto" },
  ".cm-gutters": { backgroundColor: "var(--surface-2, var(--paper))", color: "var(--muted)", borderRight: "1px solid var(--line)" },
  ".cm-activeLine": { backgroundColor: "var(--accent-soft)" },
  ".cm-activeLineGutter": { backgroundColor: "var(--accent-soft)", color: "var(--ink)" },
  ".cm-cursor": { borderLeftColor: "var(--ink)" },
  ".cm-selectionBackground, &.cm-focused .cm-selectionBackground": { backgroundColor: "var(--selection, #b7d4ff) !important" },
  ".cm-tooltip": { backgroundColor: "var(--surface)", color: "var(--ink)", border: "1px solid var(--line)", borderRadius: "6px" },
  ".cm-tooltip-autocomplete ul li[aria-selected]": { backgroundColor: "var(--accent)", color: "var(--on-accent, #fff)" },
  ".cm-lintRange-error": { backgroundImage: "none", textDecoration: "underline wavy var(--danger)", textUnderlineOffset: "3px" },
  ".cm-diagnostic-error": { borderLeft: "3px solid var(--danger)" },
});

export async function creerEditeur({ parent, valeur, surChangement, surSauvegarde }) {
  const completions = (context) => {
    const mot = context.matchBefore(/[@!<\w"À-ÿ]+/);
    if (!mot || (mot.from === mot.to && !context.explicit)) return null;
    const options = MOTS_CLES.map(label => ({ label, type: "keyword", boost: 0 }))
      .concat(nomsDeclares(context.state.doc.toString()).map(label => ({ label, type: "class", boost: 2 })));
    return { from: mot.from, options, validFor: /^[@!<\w"À-ÿ]*$/ };
  };

  let vue;
  const etat = EditorState.create({
    doc: valeur,
    extensions: [
      lineNumbers(), highlightActiveLineGutter(), highlightActiveLine(), drawSelection(), lintGutter(),
      history(), bracketMatching(), closeBrackets(), langage, syntaxHighlighting(coloration), theme,
      autocompletion({ override: [completions] }),
      EditorView.contentAttributes.of({ "aria-label": "Code PlantUML", spellcheck: "false" }),
      keymap.of([
        { key: "Mod-s", preventDefault: true, run: () => { surSauvegarde(); return true; } },
        ...closeBracketsKeymap, ...defaultKeymap, ...historyKeymap, ...completionKeymap, indentWithTab,
      ]),
      EditorView.updateListener.of(u => { if (u.docChanged) surChangement(); }),
    ],
  });
  vue = new EditorView({ state: etat, parent });

  const selectionner = (debut, fin) => {
    vue.dispatch({ selection: { anchor: debut, head: fin }, scrollIntoView: true });
    vue.focus();
  };

  return {
    nom: "codemirror",
    valeur: () => vue.state.doc.toString(),
    remplacer(texte) {                       // un seul changement : annulable avec Ctrl+Z
      vue.dispatch({ changes: { from: 0, to: vue.state.doc.length, insert: texte } });
    },
    annuler: () => { undo(vue); vue.focus(); },
    retablir: () => { redo(vue); vue.focus(); },
    focus: () => vue.focus(),
    inserer(nom) {
      const code = vue.state.doc.toString();
      const s = preparerSnippet(nom, code);
      if (!s) return;
      if (s.mode === "ligne") {
        const ligne = vue.state.doc.lineAt(vue.state.selection.main.head);
        vue.dispatch({ changes: { from: ligne.to, insert: "\n" + s.texte } });
        const base = ligne.to + 1;
        selectionner(base + s.debut, base + s.fin);
      } else {
        const fin = code.lastIndexOf("@enduml");
        const pos = fin === -1 ? code.length : fin;
        const prefixe = pos > 0 && code[pos - 1] !== "\n" ? "\n" : "";
        vue.dispatch({ changes: { from: pos, insert: prefixe + s.texte + "\n" } });
        const base = pos + prefixe.length;
        selectionner(base + s.debut, base + s.fin);
      }
    },
    allerALaLigne(n) {
      const l = vue.state.doc.line(Math.min(Math.max(n || 1, 1), vue.state.doc.lines));
      selectionner(l.from, l.to);
    },
    diagnostic(ligneNumero, message) {      // souligne la ligne fautive
      const doc = vue.state.doc;
      const n = Math.min(Math.max(ligneNumero || 1, 1), doc.lines);
      const l = doc.line(n);
      vue.dispatch(setDiagnostics(vue.state, [{ from: l.from, to: Math.max(l.to, l.from + 1), severity: "error", message }]));
    },
    effacerDiagnostic: () => vue.dispatch(setDiagnostics(vue.state, [])),
  };
}
