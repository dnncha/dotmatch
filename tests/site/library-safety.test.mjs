import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { auditLibrary, formatTargetsTsv, parseLibrary, parseLibraryWithMeta, LIMITS } from '../../lib/library-safety.ts';
const panel = (...sequences) => sequences.map((sequence, i) => ({ id: `t${i}`, sequence }));
function run(targets) { const iterator = auditLibrary(targets); for (;;) { const next = iterator.next(); if (next.done) return next.value; } }
function distance(a,b) { let n=0; for(let i=0;i<a.length;i++) if(a[i]!==b[i])n++; return n; }
function mutations(s) { const out=[]; for(let i=0;i<s.length;i++)for(const base of 'ACGT')if(base!==s[i]){ const chars=[...s];chars[i]=base;out.push(chars.join('')); } return out; }
function verify(targets, universe) {
  const report=run(targets), observations=universe ?? [...new Set(targets.flatMap(t=>[t.sequence,...mutations(t.sequence)]))];
  const candidates=s=>targets.filter(t=>distance(t.sequence,s)<=1);
  let distinct=0,ambiguous=0;
  for(const s of observations){const count=candidates(s).length;if(count>0)distinct++;if(count>1)ambiguous++;}
  assert.equal(report.distinct_observations,distinct); assert.equal(report.ambiguous_observations,ambiguous);
  for(const row of report.targets){assert.equal(row.exact_ambiguous_k0,targets.filter(t=>t.sequence===row.sequence).length>1);assert.equal(row.exact_ambiguous_k1,candidates(row.sequence).length>1);assert.equal(row.ambiguous_single_substitutions,mutations(row.sequence).filter(s=>candidates(s).length>1).length);assert.equal(row.possible_single_substitutions,3*row.sequence.length);}
  for(const witness of report.witnesses){assert.equal(witness.candidate_count,candidates(witness.observation).length);assert.deepEqual(witness.target_ids,candidates(witness.observation).map(t=>t.id).sort().slice(0,8));}
  assert.equal(report.targets_with_ambiguous_exact_reads,report.targets.filter(t=>t.exact_ambiguous_k1).length);
  assert.equal(report.targets_with_ambiguous_substitutions,report.targets.filter(t=>t.ambiguous_single_substitutions>0).length);
  return report;
}
test('isolated sequence has 1+3L observations',()=>{const r=verify(panel('AAAAAAAA'));assert.equal(r.distinct_observations,25);assert.equal(r.ambiguous_observations,0);});
test('distance one: four shared observations and ambiguous exact reads',()=>{const r=verify(panel('AAAAAAAA','CAAAAAAA'));assert.equal(r.ambiguous_observations,4);assert.equal(r.targets_with_ambiguous_exact_reads,2);assert.equal(r.targets[0].ambiguous_single_substitutions,3);});
test('distance two: two shared observations, distinct exact reads',()=>{const r=verify(panel('AAAAAAAA','CCAAAAAA'));assert.equal(r.ambiguous_observations,2);assert.equal(r.targets_with_ambiguous_exact_reads,0);});
test('distance three: disjoint radius-one neighbourhoods',()=>{assert.equal(verify(panel('AAAAAAAA','CCCAAAAA')).ambiguous_observations,0);});
test('duplicate sequences remain separate candidates',()=>{const r=verify(panel('AAAAAAAA','AAAAAAAA'));assert.equal(r.ambiguous_observations,25);assert(r.targets.every(t=>t.exact_ambiguous_k0&&t.ambiguous_single_substitutions===24));});
test('three-way overlaps are counted once, not once per pair',()=>verify(panel('AAAAAAAA','CAAAAAAA','GAAAAAAA')));
test('parser supports BOM, CRLF, headers, lowercase, TSV, CSV and blank lines',()=>{assert.deepEqual(parseLibrary('\uFEFFtarget_id\tsequence\r\na\tacgtacgt\r\n\r\nb\ttgcatgca'),[{id:'a',sequence:'ACGTACGT'},{id:'b',sequence:'TGCATGCA'}]);assert.equal(parseLibrary('id,sequence\na,AAAAAAAA')[0].id,'a');assert.equal(parseLibrary('sequence\nacgtacgt')[0].sequence,'ACGTACGT');});
test('malformed input fails closed including an empty ID before a tab',()=>{for(const text of ['', 'id\tsequence', '\tACGTACGT', 'a\tACGTNCGT','a\tACGT','a\tAAAAAAAA\nb\tAAAAAAAAA','a\tAAAAAAAA\na\tCCCCCCCC','a,b,c','"a,AAAAAAAA','a"b,AAAAAAAA','"a"x,AAAAAAAA','a\t'+'A'.repeat(33)])assert.throws(()=>parseLibrary(text),undefined,JSON.stringify(text));});
test('parser accepts bundled 3-column assignment sensitivity example and preserves gene metadata',()=>{
  const exampleText = readFileSync(new URL('../../examples/assignment_sensitivity/targets.tsv', import.meta.url), 'utf8');
  const parsed = parseLibraryWithMeta(exampleText, { filename: 'targets.tsv' });
  assert.equal(parsed.delimiter, '\t');
  assert.deepEqual(parsed.ignoredColumns, []);
  assert.equal(parsed.targets.length, 5);
  assert.deepEqual(parsed.targets.map(t => [t.id, t.gene]), [
    ['guide_A', 'GENE_A'],
    ['guide_B', 'GENE_B'],
    ['guide_C', 'GENE_C'],
    ['guide_D', 'GENE_D'],
    ['guide_D_duplicate', 'GENE_D'],
  ]);
  const report = run(parsed.targets);
  assert.equal(report.target_count, 5);
  assert.equal(report.targets.find(t => t.id === 'guide_A')?.gene, 'GENE_A');
  assert.equal(report.targets.find(t => t.id === 'guide_D_duplicate')?.exact_ambiguous_k0, true);
});
test('parser supports quoted CSV fields, escaped quotes, CRISPR headers, reordered columns and extra annotation columns',()=>{
  const csv = [
    '# Synthetic CRISPR library with comments and "quotes" in comment',
    '',
    'gene_symbol,strand,guide_seq,sgRNA,note',
    '"TP53, exon 4",+,acgtacgt,"sg_""1""","kept, ignored"',
    '"BRCA1",-,TGCATGCA,sg_2,extra',
  ].join('\r\n');
  const parsed = parseLibraryWithMeta(csv, { filename: 'guides.csv' });
  assert.equal(parsed.delimiter, ',');
  assert.deepEqual(parsed.ignoredColumns, ['strand', 'note']);
  assert.deepEqual(parsed.targets, [
    { id: 'sg_"1"', sequence: 'ACGTACGT', gene: 'TP53, exon 4' },
    { id: 'sg_2', sequence: 'TGCATGCA', gene: 'BRCA1' },
  ]);
});
test('parser supports 3-column headerless tables and # comments between rows',()=>{
  const tsv = '# header comment\ng1\tACGTACGT\tGENE1\n\n# mid comment\ng2\tTGCATGCA\tGENE2\n';
  assert.deepEqual(parseLibrary(tsv), [
    { id: 'g1', sequence: 'ACGTACGT', gene: 'GENE1' },
    { id: 'g2', sequence: 'TGCATGCA', gene: 'GENE2' },
  ]);
});
test('parser fails closed on ambiguous headers, half headers, mismatched widths, and >3 headerless columns',()=>{
  const cases = [
    ['id,sgrna,sequence\na,b,ACGTACGT', /^Error: Line 1: header contains multiple ID \(id, sgrna\) columns\./],
    ['id,sequence,guide_seq\na,ACGTACGT,ACGTACGT', /^Error: Line 1: header contains multiple sequence \(sequence, guide_seq\) columns\./],
    ['id,sequence,gene,gene_symbol\na,ACGTACGT,G1,G2', /^Error: Line 1: header contains multiple gene \(gene, gene_symbol\) columns\./],
    ['# leading comment\n\nID,sgRNA,Sequence,Guide_Seq\na,b,ACGTACGT,ACGTACGT', /^Error: Line 3: header contains multiple ID \(ID, sgRNA\); sequence \(Sequence, Guide_Seq\) columns\./],
    ['sequence\tgene\nACGTACGT\tG1', /^Error: Line 1: header matches sequence column \(sequence\), but is missing an ID column\./],
    ['# comment\n\nTarget_ID\tgene\na\tG1', /^Error: Line 3: header matches ID column \(Target_ID\), but is missing a sequence column\./],
    ['target_id,sequence,note,note\na,ACGTACGT,x,y', /^Error: Line 1: header contains duplicate column name \(note\)\.$/],
    ['target_id,sequence,\na,ACGTACGT,x', /^Error: Line 1: header contains empty header cell at column 3\.$/],
    ['target_id,sequence,,\na,ACGTACGT,x,y', /^Error: Line 1: header contains empty header cells at columns 3, 4\.$/],
    ['# comment\n\ntarget_id,sequence,Note,note,\na,ACGTACGT,x,y,z', /^Error: Line 3: header contains duplicate column name \(note\) and empty header cell at column 5\.$/],
    ['target_id\tsequence\na\tACGTACGT\nb\tTGCATGCA\textra', /^Error: Line 3: expected 2 columns to match the first row, but found 3\.$/],
    ['a\tACGTACGT\tG1\textra', /^Error: Line 1: headerless tables support 1 \(sequence\), 2 \(target_id, sequence\), or 3 \(target_id, sequence, gene\) columns\./],
  ];
  for (const [text, pattern] of cases) assert.throws(() => parseLibrary(text), pattern, JSON.stringify(text));
});
test('formatTargetsTsv exports spreadsheet-safe filtered rows with optional gene column',()=>{
  const withoutGenes = run(panel('AAAAAAAA'));
  assert.equal(
    formatTargetsTsv(withoutGenes.targets),
    'target_id\tsequence\texact_ambiguous_k0\texact_ambiguous_k1\tambiguous_single_substitutions\tpossible_single_substitutions\nt0\tAAAAAAAA\tfalse\tfalse\t0\t24\n'
  );
  const withGenes = run([{ id: '=guide_1', sequence: 'AAAAAAAA', gene: '+TP53' }]);
  assert.equal(
    formatTargetsTsv(withGenes.targets),
    "target_id\tgene\tsequence\texact_ambiguous_k0\texact_ambiguous_k1\tambiguous_single_substitutions\tpossible_single_substitutions\n'=guide_1\t'+TP53\tAAAAAAAA\tfalse\tfalse\t0\t24\n"
  );
});
test('deterministic report is invariant to input row order',()=>{const p=panel('AAAAAAAA','CAAAAAAA','GAAAAAAA');assert.deepEqual(run(p),run([...p].reverse()));});
test('all 65,536 eight-base observations checked against independent distance oracle',()=>{const universe=Array.from({length:4**8},(_,n)=>n.toString(4).padStart(8,'0').replace(/[0-3]/g,d=>'ACGT'[Number(d)]));verify(panel('AAAAAAAA','CAAAAAAA','CCAAAAAA','CCCAAAAA','ACGTACGT','ACGTACGA','AAAAAAAA'),universe);});
test('90 seeded clustered panels at 8,20,32 bases agree with independent oracle',()=>{let state=12345;const rand=()=>{state=(Math.imul(state,1664525)+1013904223)>>>0;return state;};for(const length of [8,20,32])for(let n=0;n<30;n++){const first=Array.from({length},()=> 'ACGT'[rand()%4]).join('');const sequences=[first];for(let j=0;j<7;j++){const chars=[...first];for(let k=0;k<j%4;k++)chars[rand()%length]='ACGT'[rand()%4];sequences.push(chars.join(''));}verify(panel(...sequences));}});
test('maximum supported panel is complete and yields progress',()=>{const p=Array.from({length:LIMITS.targets},(_,i)=>({id:`t${i}`,sequence:i.toString(4).padStart(32,'0').replace(/[0-3]/g,d=>'ACGT'[Number(d)])}));const it=auditLibrary(p);let yields=0;for(;;){const n=it.next();if(n.done){assert.equal(n.value.targets.length,LIMITS.targets);assert(yields>20);break;}assert(n.value.completed<=n.value.total);yields++;}});
test('oversize input is rejected rather than truncated or sampled',()=>{assert.throws(()=>parseLibrary('A'.repeat(LIMITS.characters+1)),/400,000-character/);assert.throws(()=>run(Array.from({length:2001},(_,i)=>({id:`t${i}`,sequence:'AAAAAAAA'}))),/2,000 targets/);});
test('validation errors report true 1-based line numbers, target IDs, and sequence lengths',()=>{
  assert.throws(()=>parseLibrary('   \n\n'),/^Error: Paste a library, choose a local CSV, TSV, or TXT file, or load the synthetic example\.$/);
  assert.throws(()=>parseLibrary('target_id\tsequence\n\n\tACGTACGT'),/Line 3:.*1–120 printable ASCII/);
  assert.throws(()=>parseLibrary('target_id\tsequence\n\n"a",ACGTACGT'),/Line 3:.*malformed quoted field/i);
  assert.throws(()=>parseLibrary('target_id\tsequence\n\ng1\tACGTACGT\n\ng2\tACGTACGTA'),/Line 5 \(g2\):.*9.*expected 8/);
  assert.throws(()=>parseLibrary('\n\ng_short\tACGT'),/Line 3 \(g_short\):.*4 bases.*8–32 bases/);
  assert.throws(()=>parseLibrary('target_id\tsequence\n\ng1\tACGTACGT\n\ng1\tTGCATGCA'),/Line 5: Duplicate target ID: g1/);
  assert.throws(()=>parseLibrary('target_id\tsequence\n\ng1\tACGTACGT\n\ng_bad\tACGTNCGT'),/Line 5 \(g_bad\):.*A, C, G and T/);
});
test('witness bounds and explicit scientific scope survive serialization',()=>{const r=run(Array.from({length:20},(_,i)=>({id:`t${i}`,sequence:'AAAAAAAA'})));assert.equal(r.witnesses.length,12);assert(r.witnesses_truncated);assert(r.witnesses.every(w=>w.ids_truncated&&w.target_ids.length===8));assert.equal(JSON.parse(JSON.stringify(r)).evidence_level,'exact_combinatorial_audit');assert(r.limitations.some(x=>x.includes('not observed sequencing error rates')));});
