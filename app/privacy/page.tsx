import siteMetadata from '@/data/siteMetadata'
import { genPageMetadata } from 'app/seo'

export const metadata = genPageMetadata({
  title: 'Privacy',
  description: `How ${siteMetadata.title} handles your email and personal information.`,
})

export default function Privacy() {
  return (
    <div className="divide-y divide-gray-200 dark:divide-gray-700">
      <div className="space-y-2 pb-8 pt-6 md:space-y-5">
        <h1 className="text-3xl font-extrabold leading-9 tracking-tight text-gray-900 dark:text-gray-100 sm:text-4xl sm:leading-10 md:text-6xl md:leading-14">
          Privacy
        </h1>
        <p className="text-lg leading-7 text-gray-500 dark:text-gray-400">
          The short version: I collect as little as possible, I never track you, and I will never
          sell, rent, share, or forward your information to anyone.
        </p>
      </div>

      <div className="prose max-w-none py-8 dark:prose-invert">
        <h2>The newsletter</h2>
        <ul>
          <li>
            <strong>What I store:</strong> only your email address, whether you&apos;ve confirmed,
            and the dates involved. No name, and <strong>not even your IP address</strong>.
          </li>
          <li>
            <strong>Why:</strong> solely to send you new posts, which you asked for by confirming
            your subscription (double opt-in). Nothing else.
          </li>
          <li>
            <strong>No tracking:</strong> emails contain no open-tracking pixels and no
            click-tracking links. I have no idea whether, when, or where you open them — by design.
          </li>
          <li>
            <strong>No selling or sharing:</strong> your email is never sold, rented, shared, or
            forwarded. Ever. There is no advertising and no third-party marketing.
          </li>
          <li>
            <strong>Who else touches it:</strong> two service providers act only on my behalf and
            have no right to use your data for their own purposes —{' '}
            <a
              href="https://postmarkapp.com/privacy-policy"
              target="_blank"
              rel="noopener noreferrer"
            >
              Postmark
            </a>{' '}
            to deliver the email, and{' '}
            <a
              href="https://www.digitalocean.com/legal/privacy-policy"
              target="_blank"
              rel="noopener noreferrer"
            >
              DigitalOcean
            </a>{' '}
            to host the database.
          </li>
          <li>
            <strong>Unsubscribing = deletion:</strong> every email has a one-click unsubscribe. When
            you unsubscribe, your address is <strong>permanently deleted</strong> from the list —
            not just flagged. The same applies if your address hard-bounces or reports spam.
          </li>
          <li>
            <strong>Backups:</strong> the subscriber list is backed up in encrypted form for
            disaster recovery and rotated out on a short schedule.
          </li>
          <li>
            <strong>Security logs:</strong> the mail service keeps short-lived request logs to
            catch abuse, but your IP address is stored only as a one-way keyed hash — never in the
            clear.
          </li>
        </ul>

        <h2>The website</h2>
        <p>
          The site uses{' '}
          <a href="https://plausible.io/data-policy" target="_blank" rel="noopener noreferrer">
            Plausible
          </a>
          , a privacy-friendly analytics tool that sets no cookies and collects no personal data —
          just anonymous, aggregate page counts. There are no ad trackers.
        </p>

        <h2>Questions or requests</h2>
        <p>
          Want your data removed, or have a question? Email me at{' '}
          <a href={`mailto:${siteMetadata.email}`}>{siteMetadata.email}</a> and I&apos;ll take care
          of it.
        </p>
      </div>
    </div>
  )
}
