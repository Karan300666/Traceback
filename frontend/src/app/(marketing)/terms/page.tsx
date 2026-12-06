import type { Metadata } from "next";
import Link from "next/link";

import { Fact, LegalPage, type LegalSection } from "@/components/legal/legal-page";
import { PRIVACY_PATH, TERMS_UPDATED, TERMS_VERSION } from "@/lib/legal";

export const metadata: Metadata = {
  title: "Terms of Service",
  description: "The rules for using Traceback: accounts, acceptable use, connected sources, AI answers and liability.",
  robots: { index: true, follow: true },
};

const summary = (
  <ul>
    <li>Traceback answers your questions from the Gmail, Notion and Jira accounts you connect, with citations.</li>
    <li>You must be 18 or over, keep your account secure, and use only accounts and data you are allowed to use.</li>
    <li>AI answers can be wrong: check what matters against the cited sources.</li>
    <li>
      Your data is handled as described in our <Link href={PRIVACY_PATH}>Privacy Policy</Link>. You can delete your
      account at any time.
    </li>
    <li>These terms are governed by the laws of India.</li>
  </ul>
);

const sections: LegalSection[] = [
  {
    id: "service",
    title: "The service",
    body: (
      <p>
        Traceback (&ldquo;the service&rdquo;) is a workplace assistant operated by <Fact name="OPERATOR_NAME" />{" "}
        (&ldquo;we&rdquo;, &ldquo;us&rdquo;). It searches the sources you connect, read-only, and writes answers that
        cite the email, page or ticket they came from. By creating an account or using the service you agree to these
        terms and to how we handle data as described in the <Link href={PRIVACY_PATH}>Privacy Policy</Link>. We may
        change, add or remove features at any time.
      </p>
    ),
  },
  {
    id: "accounts",
    title: "Accounts and security",
    body: (
      <ul>
        <li>You must be at least 18 years old to use Traceback.</li>
        <li>Give accurate account details, and keep your password and email account secure.</li>
        <li>You are responsible for what happens in your account. Tell us promptly if you think someone else has used it.</li>
        <li>One person per account. Do not share your account or sign in as someone else.</li>
      </ul>
    ),
  },
  {
    id: "acceptable-use",
    title: "Acceptable use",
    body: (
      <>
        <p>Do not use Traceback to:</p>
        <ul>
          <li>break the law or anyone&rsquo;s rights, including privacy and intellectual property rights;</li>
          <li>access data you are not authorised to access, or connect accounts that are not yours to connect;</li>
          <li>harass, deceive or harm others, or produce content for that purpose;</li>
          <li>probe, overload or disrupt the service, get around its limits or security, or reverse-engineer it;</li>
          <li>access the service with bots or scripts other than through the app, or resell it.</li>
        </ul>
        <p>We may limit or suspend accounts that break these rules.</p>
      </>
    ),
  },
  {
    id: "connections",
    title: "Third-party connections and permissions",
    body: (
      <ul>
        <li>
          Connecting Gmail, Notion or Jira gives Traceback read-only access through that service&rsquo;s own permission
          screen. You confirm you are allowed to grant that access, including under your employer&rsquo;s rules for
          work accounts.
        </li>
        <li>
          Those services are run by Google, Notion and Atlassian under their own terms, which still apply to you. We are
          not responsible for their availability or for the content in them.
        </li>
        <li>
          You can disconnect a source at any time on the Connections page. For Jira, also remove Traceback from your
          Atlassian connected apps, as Atlassian does not let apps revoke their own access.
        </li>
      </ul>
    ),
  },
  {
    id: "ai-answers",
    title: "AI answers",
    body: (
      <ul>
        <li>
          Answers are written by AI models from what the search found. They may be wrong, incomplete or out of date, and
          a citation may not fully support the sentence it is attached to.
        </li>
        <li>
          Check important facts against the cited sources before you rely on them. Traceback marks sentences whose
          citations it could not verify.
        </li>
        <li>Answers are not legal, financial, medical or other professional advice.</li>
        <li>You keep all rights in your content. You allow us to process it only to run the service for you.</li>
      </ul>
    ),
  },
  {
    id: "no-warranty",
    title: "No warranty",
    body: (
      <p>
        The service is provided &ldquo;as is&rdquo; and &ldquo;as available&rdquo;. To the extent the law allows, we
        make no promises that it will be uninterrupted, error-free or fit for a particular purpose, or that answers will
        be accurate or complete.
      </p>
    ),
  },
  {
    id: "liability",
    title: "Limitation of liability",
    body: (
      <p>
        To the extent the law allows, we are not liable for indirect, incidental, special or consequential losses, or
        for lost profits, data, business or goodwill, arising from your use of the service or reliance on its answers.
        Nothing in these terms limits liability that cannot be limited by law.
      </p>
    ),
  },
  {
    id: "termination",
    title: "Termination and account deletion",
    body: (
      <ul>
        <li>
          You can stop using Traceback at any time and delete your account in Settings → Security. Deletion is
          immediate and permanent, as described in the <Link href={`${PRIVACY_PATH}#retention`}>Privacy Policy</Link>.
        </li>
        <li>
          We may suspend or close an account that breaks these terms or puts the service or others at risk, and we may
          end the service; where reasonable we will tell you first.
        </li>
      </ul>
    ),
  },
  {
    id: "changes",
    title: "Changes to these terms",
    body: (
      <p>
        We may update these terms. The new version is published here with a new version number and date, and for
        significant changes we will email you before they take effect. If you keep using Traceback after that, the new
        terms apply; if you do not agree, delete your account.
      </p>
    ),
  },
  {
    id: "law",
    title: "Governing law",
    body: (
      <p>
        These terms are governed by the laws of India, and the courts of India have jurisdiction over any dispute about
        them, without depriving you of protections the law of your country gives you.
      </p>
    ),
  },
  {
    id: "contact",
    title: "Contact",
    body: (
      <p>
        <Fact name="OPERATOR_NAME" />, <Fact name="OPERATOR_ADDRESS" />. Email: <Fact name="PRIVACY_CONTACT_EMAIL" email />.
      </p>
    ),
  },
];

export default function TermsPage() {
  return (
    <LegalPage
      title="Terms of Service"
      version={TERMS_VERSION}
      updated={TERMS_UPDATED}
      summaryTitle="In short"
      summary={summary}
      sections={sections}
    />
  );
}
