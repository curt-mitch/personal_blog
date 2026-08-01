'use client'

import { useRef, useState } from 'react'

const NEWSLETTER_URL = process.env.NEXT_PUBLIC_NEWSLETTER_URL

/**
 * Signup form for the standalone Postmark newsletter service (see
 * `newsletter-service/`). Posts JSON to the service's `/subscribe` endpoint
 * (double opt-in — the user must confirm via email). Renders nothing until
 * NEXT_PUBLIC_NEWSLETTER_URL is configured, so the site is safe before the
 * service is deployed.
 *
 * The markup mirrors the portable HTMX partial served at the service's `/embed`
 * so a future HTMX site can drop in the same form.
 */
const NewsletterSignup = ({
  title = 'Subscribe to the newsletter',
  stacked = false,
}: {
  title?: string
  // stacked: email input on its own row above a normal-width button (used on the
  // Follow page). Default is the compact inline input + button used elsewhere.
  stacked?: boolean
}) => {
  const inputEl = useRef<HTMLInputElement>(null)
  const honeypotEl = useRef<HTMLInputElement>(null)
  const [error, setError] = useState(false)
  const [message, setMessage] = useState('')
  const [subscribed, setSubscribed] = useState(false)

  if (!NEWSLETTER_URL) return null

  const subscribe = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(false)
    setMessage('')
    try {
      const res = await fetch(`${NEWSLETTER_URL}/subscribe`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({
          email: inputEl.current?.value,
          website: honeypotEl.current?.value ?? '',
        }),
      })
      const data = await res.json()
      if (!res.ok) {
        setError(true)
        setMessage(
          data?.error ||
            'Something went wrong on our end. The site administrator has been notified — please try again later.'
        )
        return
      }
      if (inputEl.current) inputEl.current.value = ''
      setSubscribed(true)
      setMessage(data?.message || 'Check your inbox to confirm your subscription.')
    } catch {
      // Request never reached the server (offline / service down), so nothing was logged.
      setError(true)
      setMessage("We couldn't reach the newsletter service. Please try again later.")
    }
  }

  return (
    <div>
      <div className="pb-1 text-lg font-semibold text-gray-800 dark:text-gray-100">{title}</div>
      <form
        className={stacked ? 'flex flex-col' : 'flex flex-col sm:flex-row'}
        onSubmit={subscribe}
      >
        <div>
          <label htmlFor="email-input">
            <span className="sr-only">Email address</span>
            <input
              autoComplete="email"
              className="focus:ring-primary-600 w-72 rounded-md px-4 focus:border-transparent focus:outline-none focus:ring-2 dark:bg-black"
              id="email-input"
              name="email"
              placeholder={subscribed ? "You're subscribed!  🎉" : 'Enter your email'}
              ref={inputEl}
              required
              type="email"
              disabled={subscribed}
            />
          </label>
        </div>
        {/* Honeypot: hidden from humans, tempting to bots. */}
        <input
          ref={honeypotEl}
          type="text"
          name="website"
          tabIndex={-1}
          autoComplete="off"
          aria-hidden="true"
          className="absolute left-[-9999px] h-px w-px opacity-0"
        />
        <div className={stacked ? 'mt-3' : 'mt-2 flex w-full rounded-md shadow-sm sm:ml-3 sm:mt-0'}>
          <button
            className={`bg-primary-500 rounded-md py-2 font-medium text-white ${
              stacked ? 'px-6' : 'w-full px-4 sm:py-0'
            } ${
              subscribed ? 'cursor-default' : 'hover:bg-primary-700 dark:hover:bg-primary-400'
            } focus:ring-primary-600 focus:outline-none focus:ring-2 focus:ring-offset-2 dark:ring-offset-black`}
            type="submit"
            disabled={subscribed}
          >
            {subscribed ? 'Thank you!' : 'Sign up'}
          </button>
        </div>
      </form>
      {message && (
        <div
          className={`w-72 pt-2 text-sm sm:w-96 ${
            error ? 'text-red-500 dark:text-red-400' : 'text-gray-700 dark:text-gray-300'
          }`}
        >
          {message}
        </div>
      )}
      <p className="w-72 pt-2 text-xs text-gray-500 dark:text-gray-400 sm:w-96">
        No tracking, no spam, never sold or shared — unsubscribe (one click) deletes your email.{' '}
        <a href="/privacy" className="underline hover:text-primary-500">
          Privacy
        </a>
        .
      </p>
    </div>
  )
}

export default NewsletterSignup
