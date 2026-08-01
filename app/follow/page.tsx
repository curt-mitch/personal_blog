import siteMetadata from '@/data/siteMetadata'
import SocialIcon from '@/components/social-icons'
import NewsletterSignup from '@/components/NewsletterSignup'
import { genPageMetadata } from 'app/seo'

export const metadata = genPageMetadata({
  title: 'Follow',
  description: `Follow ${siteMetadata.title} by email newsletter, RSS, or on social media.`,
})

export default function Follow() {
  return (
    <div className="divide-y divide-gray-200 dark:divide-gray-700">
      <div className="space-y-2 pb-8 pt-6 md:space-y-5">
        <h1 className="text-3xl font-extrabold leading-9 tracking-tight text-gray-900 dark:text-gray-100 sm:text-4xl sm:leading-10 md:text-6xl md:leading-14">
          Follow
        </h1>
        <p className="text-lg leading-7 text-gray-500 dark:text-gray-400">
          Pick whatever fits how you like to read. New posts go out by email and RSS at the same
          time — same full content, no account required.
        </p>
      </div>

      <div className="space-y-10 py-8">
        {/* Newsletter */}
        <section>
          <h2 className="text-2xl font-bold tracking-tight text-gray-900 dark:text-gray-100">
            Email newsletter
          </h2>
          <p className="mt-2 max-w-2xl text-gray-600 dark:text-gray-400">
            Get new posts delivered to your inbox. It&apos;s double opt-in (you&apos;ll confirm via
            a link). I don&apos;t track opens or clicks, and I&apos;ll never sell, share, or forward
            your email — it&apos;s only used to send you posts, and unsubscribing (one click)
            permanently deletes it. No spam, ever. See the{' '}
            <a href="/privacy" className="text-primary-500 hover:text-primary-600">
              privacy promise
            </a>
            .
          </p>
          <div className="mt-4">
            <NewsletterSignup title="Subscribe by email" stacked />
          </div>
        </section>

        {/* RSS */}
        <section>
          <h2 className="text-2xl font-bold tracking-tight text-gray-900 dark:text-gray-100">
            RSS
          </h2>
          <p className="mt-2 max-w-2xl text-gray-600 dark:text-gray-400">
            Prefer a reader? The feed carries the full post content, not just summaries. You can
            also subscribe to a single topic from any{' '}
            <a href="/tags" className="text-primary-500 hover:text-primary-600">
              tag page
            </a>
            .
          </p>
          <div className="mt-4 flex items-center space-x-3">
            <SocialIcon kind="rss" href="/feed.xml" size={6} />
            <a
              href="/feed.xml"
              className="text-primary-500 hover:text-primary-600 font-medium"
              target="_blank"
              rel="noopener noreferrer"
            >
              Subscribe to the RSS feed
            </a>
          </div>
        </section>

        {/* Elsewhere */}
        <section>
          <h2 className="text-2xl font-bold tracking-tight text-gray-900 dark:text-gray-100">
            Elsewhere
          </h2>
          <p className="mt-2 max-w-2xl text-gray-600 dark:text-gray-400">Find me around the web.</p>
          <div className="mt-4 flex space-x-4">
            <SocialIcon kind="mastodon" href={siteMetadata.mastodon} size={6} />
            <SocialIcon kind="github" href={siteMetadata.github} size={6} />
            <SocialIcon kind="gitlab" href={siteMetadata.gitlab} size={6} />
            <SocialIcon kind="linkedin" href={siteMetadata.linkedin} size={6} />
            <SocialIcon kind="mail" href={`mailto:${siteMetadata.email}`} size={6} />
          </div>
        </section>
      </div>
    </div>
  )
}
