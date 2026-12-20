import katex from 'katex'
import 'katex/contrib/mhchem'
import 'katex/dist/katex.min.css'

// 仅将化学式字符交给 mhchem，普通文本和不完整输入保持原样。
const species = String.raw`\d*(?:[A-Z][a-z]?\d*|\([A-Za-z0-9]+\)\d*)+(?:\^\d*[+-])?`
const side = `${species}(?:[ \\t]*\\+[ \\t]*${species})*`
const chemistry = new RegExp(`(?<![a-zA-Z])(${side}\\s*(?:<=>|->|→|⇌)\\s*${side}|${species})(?![a-zA-Z])`, 'g')

export function Chemistry({ text }: { text: string }) {
  return <>{text.split(chemistry).map((part, i) => {
    if (i % 2 === 0 || !/[0-9^→⇌>]/.test(part)) return part
    if (/[→⇌>]/.test(part)) {
      const equation = part.replace('→', '->').replace('⇌', '<=>')
      try {
        const html = katex.renderToString(`\\ce{${equation}}`, { trust: false })
        return <span key={i} className="equation" dangerouslySetInnerHTML={{ __html: html }} />
      } catch {
        return part
      }
    }
    return <span key={i} className="formula">{part.split(/(\^\d*[+-]|(?<=[A-Za-z)])\d+)/).map((token, j) =>
      j % 2 === 0 ? token : token.startsWith('^')
        ? <sup key={j}>{token.slice(1)}</sup> : <sub key={j}>{token}</sub>)}</span>
  })}</>
}
