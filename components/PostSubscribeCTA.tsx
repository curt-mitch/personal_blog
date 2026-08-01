import Link from './Link'

/**
 * Small note shown at the end of every blog post inviting readers to follow by
 * email or RSS. `not-prose` keeps it out of the article's typography styles.
 */
const PostSubscribeCTA = () => (
  <div className="not-prose mt-10 rounded-lg border border-gray-200 bg-gray-50 p-4 dark:border-gray-700 dark:bg-gray-800/50">
    <p className="text-sm text-gray-700 dark:text-gray-300">
      Enjoyed this? Get new posts{' '}
      <Link href="/follow" className="text-primary-500 hover:text-primary-600 font-medium">
        by email
      </Link>{' '}
      or subscribe via{' '}
      <a
        href="/feed.xml"
        className="text-primary-500 hover:text-primary-600 font-medium"
        target="_blank"
        rel="noopener noreferrer"
      >
        RSS
      </a>
      . No tracking, unsubscribe anytime.
    </p>
  </div>
)

export default PostSubscribeCTA
