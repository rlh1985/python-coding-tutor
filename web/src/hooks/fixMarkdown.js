/**
 * During streaming, the LLM may have an unclosed code fence (```).
 * An odd number of fences causes the markdown parser to treat the rest
 * of the document as a code block, making it look broken mid-stream.
 * We close any open fence so the parser produces sensible output.
 */
import { logger } from './logger.js'

export function fixStreamingMarkdown(text) {
  const fences = (text.match(/^ {0,3}```/gm) || []).length
  if (fences % 2 !== 0) {
    logger.debug('fixMD', `Odd fences (${fences}), closing. len=${text.length}`)
    return text + '\n```'
  }
  return text
}
