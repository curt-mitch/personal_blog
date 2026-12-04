import { readFileSync, writeFileSync, mkdirSync } from 'fs'
import path from 'path'
import GithubSlugger from 'github-slugger'
import { escape } from 'pliny/utils/htmlEscaper.js'
import { remark } from 'remark'
import remarkGfm from 'remark-gfm'
import remarkHtml from 'remark-html'
import siteMetadata from '../data/siteMetadata.js'
import tagData from '../app/tag-data.json' with { type: 'json' }

// Read generated JSON from disk: the generated .mjs files import JSON without an
// import attribute (so Next 13 can compile them), which Node 22+ rejects.
const allBlogs = JSON.parse(
  readFileSync(new URL('../.contentlayer/generated/Blog/_index.json', import.meta.url), 'utf-8')
)

// Render a post's raw markdown body to HTML for <content:encoded>. MDX-only
// syntax (import/export lines) is stripped first; any JSX components degrade to
// plain text, which is acceptable for feed readers and email.
const markdownProcessor = remark().use(remarkGfm).use(remarkHtml, { sanitize: false })

async function renderPostHtml(config, post) {
  const raw = (post.body?.raw ?? '')
    .split('\n')
    .filter((line) => !/^\s*(import|export)\s/.test(line))
    .join('\n')
  const bodyHtml = String(await markdownProcessor.process(raw))
  const canonical = `${config.siteUrl}/blog/${post.slug}`
  const html = `${bodyHtml}\n<p><a href="${canonical}">Read on ${escape(config.title)} &raquo;</a></p>`
  // Guard the CDATA section against a literal "]]>" appearing in post content.
  return html.replace(/]]>/g, ']]]]><![CDATA[>')
}

const generateRssItem = async (config, post) => {
  const contentHtml = await renderPostHtml(config, post)
  return `
  <item>
    <guid>${config.siteUrl}/blog/${post.slug}</guid>
    <title>${escape(post.title)}</title>
    <link>${config.siteUrl}/blog/${post.slug}</link>
    ${post.summary && `<description>${escape(post.summary)}</description>`}
    <content:encoded><![CDATA[${contentHtml}]]></content:encoded>
    <pubDate>${new Date(post.date).toUTCString()}</pubDate>
    <author>${config.email} (${config.author})</author>
    ${post.tags && post.tags.map((t) => `<category>${t}</category>`).join('')}
  </item>
`
}

const generateRss = async (config, posts, page = 'feed.xml') => {
  const items = (await Promise.all(posts.map((post) => generateRssItem(config, post)))).join('')
  return `
  <rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:content="http://purl.org/rss/1.0/modules/content/">
    <channel>
      <title>${escape(config.title)}</title>
      <link>${config.siteUrl}/blog</link>
      <description>${escape(config.description)}</description>
      <language>${config.language}</language>
      <managingEditor>${config.email} (${config.author})</managingEditor>
      <webMaster>${config.email} (${config.author})</webMaster>
      <lastBuildDate>${new Date(posts[0].date).toUTCString()}</lastBuildDate>
      <atom:link href="${config.siteUrl}/${page}" rel="self" type="application/rss+xml"/>
      ${items}
    </channel>
  </rss>
`
}

async function generateRSS(config, allBlogs, page = 'feed.xml') {
  const publishPosts = allBlogs.filter((post) => post.draft !== true)
  // RSS for blog post
  if (publishPosts.length > 0) {
    const rss = await generateRss(config, publishPosts)
    writeFileSync(`./public/${page}`, rss)
  }

  if (publishPosts.length > 0) {
    for (const tag of Object.keys(tagData)) {
      const filteredPosts = allBlogs.filter((post) =>
        post.tags.map((t) => GithubSlugger.slug(t)).includes(tag)
      )
      const rss = await generateRss(config, filteredPosts, `tags/${tag}/${page}`)
      const rssPath = path.join('public', 'tags', tag)
      mkdirSync(rssPath, { recursive: true })
      writeFileSync(path.join(rssPath, page), rss)
    }
  }
}

const rss = async () => {
  await generateRSS(siteMetadata, allBlogs)
  console.log('RSS feed generated...')
}
export default rss
