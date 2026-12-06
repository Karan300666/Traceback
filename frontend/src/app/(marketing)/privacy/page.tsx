import type { Metadata } from "next";
import Link from "next/link";

import { Ext, Fact, LegalPage, type LegalSection } from "@/components/legal/legal-page";
import { ATLASSIAN_APPS_URL } from "@/lib/connections";
import { PRIVACY_UPDATED, PRIVACY_VERSION, TERMS_PATH } from "@/lib/legal";

export const metadata: Metadata = {
  title: "Privacy Policy",
  description:
    "What Traceback stores, what it reads from Gmail, Notion and Jira, who receives it, and how to delete it.",
  robots: { index: true, follow: true },
};

const OPENAI_DATA_URL = "https://developers.openai.com/api/docs/guides/your-data";
const GOOGLE_USER_DATA_POLICY_URL = "https://developers.google.com/terms/api-services-user-data-policy";
const GOOGLE_LIMITED_USE_URL = "https://developers.google.com/terms/api-services-user-data-policy#limited_use";
const GOOGLE_WORKSPACE_POLICY_URL = "https://developers.google.com/workspace/workspace-api-user-data-developer-policy";
const GOOGLE_PERMISSIONS_URL = "https://myaccount.google.com/connections";

const summary = (
  <ul>
    <li>
      We store your account, your conversations (questions, answers and the excerpts each answer cites), and short
      facts we learn from your questions (&ldquo;memories&rdquo;).
    </li>
    <li>
      When you ask a question, we search your connected Gmail, Notion and Jira live, with read-only access. Your
      question and the relevant excerpts go to OpenAI, which writes the answer.
    </li>
    <li>We never sell your data, use it for advertising, or use it to train AI models.</li>
    <li>Our performance and error tracing records IDs, counts and timings, never the text of your messages or sources.</li>
    <li>
      You can delete a conversation, disconnect a source, or delete your whole account at any time in the app.
      Deleting your account removes your data from our database immediately.
    </li>
  </ul>
);

const sections: LegalSection[] = [
  {
    id: "who-we-are",
    title: "Who we are",
    body: (
      <>
        <p>
          Traceback is a workplace assistant that answers questions from your Gmail, Notion and Jira, with citations to
          the email, page or ticket each statement came from. It is operated by <Fact name="OPERATOR_NAME" />,{" "}
          <Fact name="OPERATOR_ADDRESS" /> (&ldquo;we&rdquo;, &ldquo;us&rdquo;).
        </p>
        <p>
          For anything about your data, write to <Fact name="PRIVACY_CONTACT_EMAIL" email />. This policy works together
          with our <Link href={TERMS_PATH}>Terms of Service</Link>.
        </p>
      </>
    ),
  },
  {
    id: "what-we-store",
    title: "What we store",
    body: (
      <>
        <h3>Account details</h3>
        <ul>
          <li>Your email address, your name, and when you verified your email address.</li>
          <li>
            If you set a password: only a bcrypt hash of it, never the password itself. Accounts that sign in with
            Google or an emailed code may have no password at all.
          </li>
          <li>
            If you sign in with Google: your Google account ID, plus the name and email address Google shares with us
            (we ask only for <code>openid</code>, <code>email</code> and <code>profile</code>).
          </li>
        </ul>

        <h3>Sessions and one-time codes</h3>
        <ul>
          <li>
            A record of each signed-in session (when it started and, if you signed out, when it ended). Session refresh
            tokens are stored only as hashes.
          </li>
          <li>
            Email verification links, sign-in codes, password reset links and account deletion codes are stored only as
            hashes, expire within an hour at most, and are removed by a daily cleanup once expired.
          </li>
        </ul>

        <h3>Conversations and messages</h3>
        <ul>
          <li>Your questions and Traceback&rsquo;s answers, and a title made from the first words of your first question.</li>
          <li>A short running summary of each conversation, written by the AI model, used to keep follow-up questions in context.</li>
          <li>
            For each answer: the search plan (which sources were searched and with which keywords), the citation check
            result, and the <strong>sources the answer was based on</strong>: for each one its title, link, author or
            assignee, date and an excerpt of its text (up to 1,500 characters). This is what lets you open the
            citations later.
          </li>
        </ul>

        <h3>Memories</h3>
        <p>
          After an answer, the AI model may pick out short, lasting facts from your question and the answer, such as
          your role, the projects you work on, your preferences, or what a nickname refers to. We store each fact with
          the question it came from and a numeric representation (an embedding) used to find it again. Facts about
          projects expire after 90 days; a newer fact that contradicts an older one replaces it. Memories are used only
          for your own questions. The app does not yet show your memories; you can ask us for them or have them deleted
          (see <a href="#your-rights">Your rights</a>).
        </p>

        <h3>Connections</h3>
        <p>
          For each source you connect: which service it is, its status, an account label (your Gmail address, your
          Notion workspace name, or your Jira site), the permissions granted, and the access and refresh tokens that
          let us search it. <strong>Tokens are encrypted</strong> before they are stored. For Jira we also store the
          site you chose (its ID, name and address).
        </p>

        <h3>Background jobs</h3>
        <p>
          Work done after an answer (memories, summaries) and account emails runs as background jobs. A job record
          holds the job&rsquo;s type and the IDs it works on (your user, conversation or message ID), never message
          text. Finished jobs are removed after 7 days; failed jobs are kept so we can investigate them.
        </p>

        <h3>Short-lived data</h3>
        <ul>
          <li>Search results, encrypted, for 60 seconds, so a follow-up question does not search again.</li>
          <li>
            Rate-limit counters, keyed by a hash of your IP address, email address or user ID, for at most 24 hours.
          </li>
          <li>Markers for ended sessions, one-time connection tickets and sign-in flow state, for minutes.</li>
        </ul>

        <h3>Trace metadata</h3>
        <p>
          To measure speed and find errors we record traces: which steps ran, how long they took, IDs (user,
          conversation, message, turn), counts, routes, model names, token counts, estimated cost and error codes. See{" "}
          <a href="#recipients">Who receives your data</a> for what is and is not in them.
        </p>
      </>
    ),
  },
  {
    id: "sources",
    title: "What we read from Gmail, Notion and Jira",
    body: (
      <>
        <p>
          We read your sources only when you ask a question that needs them, live, at that moment, and only with
          read-only access. We never send, change, delete or create anything in them.
        </p>
        <ul>
          <li>
            <strong>Gmail</strong> (permission <code>gmail.readonly</code>): we run searches built from your question
            and read up to 8 matching emails per search: subject, sender, date and the message text (attachments are
            skipped, quoted earlier replies are cut, and only the first 1,500 characters are used). When you connect, we
            also read your Gmail address to label the connection.
          </li>
          <li>
            <strong>Notion</strong>: only the pages you choose to share with Traceback on Notion&rsquo;s connection
            screen. We search their titles and read the text of up to 5 pages per search (first 1,500 characters). We
            also read your workspace&rsquo;s name.
          </li>
          <li>
            <strong>Jira</strong> (permissions <code>read:jira-work</code>, <code>read:jira-user</code> and{" "}
            <code>offline_access</code>): we search issues on the site you chose and read each issue&rsquo;s key,
            summary, status, assignee, last update and description (first 1,000 characters). When you connect, we read
            the list of Jira sites your account can access.
          </li>
        </ul>
        <h3>What of it is saved</h3>
        <p>
          Only what an answer actually used: the answer itself and the excerpts of the sources it was based on, stored
          with the conversation (see <a href="#what-we-store">What we store</a>), plus any memory drawn from your
          question and the answer. Everything else we read is discarded once the answer is written, apart from the
          60-second encrypted search cache.
        </p>
      </>
    ),
  },
  {
    id: "how-we-use",
    title: "How we use your data",
    body: (
      <ul>
        <li>To answer your questions, with citations, and to check that each citation supports what it is attached to.</li>
        <li>To keep your conversation history and to keep follow-up questions in context.</li>
        <li>To remember lasting facts about your work, so later answers fit you better (memories).</li>
        <li>
          To run your account: sign-in, sessions, protecting against abuse (rate limits), and sending account emails
          (verification, sign-in codes, password reset and change notices, account deletion codes and confirmation).
        </li>
        <li>To keep the service working: measuring speed and finding errors, using trace metadata only.</li>
      </ul>
    ),
  },
  {
    id: "recipients",
    title: "Who receives your data",
    body: (
      <>
        <p>We do not sell or rent your data to anyone. These services process it for us, only to run Traceback:</p>
        <ul>
          <li>
            <strong>OpenAI</strong> (AI models): your question, the recent messages and summary of the conversation,
            recalled memories, and the source excerpts found for the question, to plan the search, write the answer,
            check citations, extract memories and update the summary. Questions, excerpts, Notion page titles and
            memories are also sent to compute embeddings, which rank results and find memories. See{" "}
            <a href="#ai-processing">AI processing</a>.
          </li>
          <li>
            <strong>Neon</strong> (database hosting): everything listed under <a href="#what-we-store">What we store</a>.
          </li>
          <li>
            <strong>Upstash</strong> (Redis hosting): the short-lived data listed above (encrypted search results,
            hashed rate-limit counters, session markers, one-time tickets).
          </li>
          <li>
            <strong>Resend</strong> (email delivery): your email address, your name, and the content of the account
            emails we send you (links and codes).
          </li>
          <li>
            <strong>Pydantic Logfire</strong> (tracing): the trace metadata described above. Traces never contain the
            text of your questions, answers, prompts, emails, pages or tickets, and never your search terms. Like most
            web request logs, they can include technical request details such as an IP address or browser type. If
            browser tracing is turned on, your browser also reports how long each answer took to arrive, with the
            conversation and turn IDs.
          </li>
          <li>
            <strong>Hosting</strong>: <Fact name="HOSTING_PROVIDERS" /> run the web app and API, so your requests pass
            through them.
          </li>
          <li>
            <strong>Google, Notion and Atlassian</strong>, as the sources you connect: we send them search requests
            built from your question&rsquo;s keywords and receive the matching data. When you sign in with Google,
            Google tells us your name and email address.
          </li>
        </ul>
        <p>
          We may also disclose data when the law requires it. Stored data is kept in: <Fact name="DATA_REGION" />. Some
          of the services above may process data in other countries, including the United States.
        </p>
      </>
    ),
  },
  {
    id: "ai-processing",
    title: "AI processing",
    body: (
      <>
        <p>
          Answers are written by OpenAI models through OpenAI&rsquo;s API. We send each request with storage turned off
          (<code>store: false</code>), so OpenAI does not keep the response for later retrieval. According to
          OpenAI&rsquo;s{" "}
          <Ext href={OPENAI_DATA_URL}>data controls documentation</Ext>:
        </p>
        <blockquote>
          &ldquo;As of March 1, 2023, data sent to the OpenAI API is not used to train or improve OpenAI models (unless
          you explicitly opt in to share data with us).&rdquo;
        </blockquote>
        <blockquote>
          &ldquo;By default, abuse monitoring logs are generated for all API feature usage and retained for up to 30
          days, unless longer retention is required by law&rdquo;
        </blockquote>
        <p>
          We have not opted in to share data with OpenAI for training. This means the questions and excerpts we send
          may be kept by OpenAI for up to 30 days for abuse monitoring, and are then deleted unless the law requires
          otherwise. They are not used to train OpenAI&rsquo;s models.
        </p>
        <p>
          AI answers can be wrong or incomplete. Every answer shows its citations and marks sentences whose citations
          could not be verified; check important facts against the cited source.
        </p>
      </>
    ),
  },
  {
    id: "google-data",
    title: "Google user data",
    body: (
      <>
        <p>
          <strong>
            The use of information received from Google Workspace scopes will adhere to the{" "}
            <Ext href={GOOGLE_USER_DATA_POLICY_URL}>Google User Data Policy</Ext>, including the{" "}
            <Ext href={GOOGLE_LIMITED_USE_URL}>Limited Use requirements</Ext>.
          </strong>{" "}
          Traceback&rsquo;s use of all information received from Google APIs, including Google sign-in, also adheres to
          the <Ext href={GOOGLE_USER_DATA_POLICY_URL}>Google API Services User Data Policy</Ext>, including the Limited
          Use requirements.
        </p>
        <h3>What we access and why</h3>
        <ul>
          <li>
            Gmail, read-only (<code>gmail.readonly</code>): to find and quote the emails that answer the questions you
            ask in Traceback, as described under <a href="#sources">What we read</a>. The answers and their citations are
            shown to you in the app.
          </li>
          <li>Google sign-in (<code>openid</code>, <code>email</code>, <code>profile</code>): to create and sign in to your account.</li>
        </ul>
        <h3>Our commitments</h3>
        <ul>
          <li>
            We use Google user data only to provide and improve the question-answering features you see in Traceback.
          </li>
          <li>
            We transfer it only to provide those features with your consent (to OpenAI, to write answers, and to the
            infrastructure providers listed above), for security purposes, to comply with the law, or as part of a
            merger, acquisition or sale of assets after obtaining your explicit prior consent.
          </li>
          <li>
            <strong>We do not sell Google user data and do not use or transfer it for advertising</strong>, including
            retargeting, personalised or interest-based advertising, and we do not use it to determine
            credit-worthiness or for lending.
          </li>
          <li>
            <strong>We do not use Google user data to create, train or improve any machine-learning or AI model</strong>
            , neither generalised models nor personalised ones. OpenAI does not train on it either (see{" "}
            <a href="#ai-processing">AI processing</a>).
          </li>
          <li>
            <strong>No human reads your Google user data</strong>, except with your explicit consent for specific
            messages (for example, when you ask us for help with a particular answer), when necessary for security
            purposes such as investigating a bug or abuse, to comply with the law, or when the data is aggregated and
            anonymised for internal operations.
          </li>
          <li>Our staff, contractors and successors must follow the same rules.</li>
        </ul>
        <p>Google&rsquo;s Limited Use requirements, as stated in the{" "}
          <Ext href={GOOGLE_WORKSPACE_POLICY_URL}>Google Workspace API User Data and Developer Policy</Ext>, which we follow:</p>
        <blockquote>
          <p>Limit your use of data to providing or improving your appropriate use case or features that are visible and prominent in the requesting application&rsquo;s user interface.</p>
          <p>Transfers of data are not allowed, except:</p>
          <ul>
            <li>To provide or improve your appropriate use case or user-facing features that are visible and prominent in the requesting application&rsquo;s user interface and only with the user&rsquo;s consent;</li>
            <li>For security purposes (for example, investigating abuse);</li>
            <li>To comply with applicable laws and/or regulations; or,</li>
            <li>As part of a merger, acquisition or sale of assets of the developer after obtaining explicit prior consent from the user.</li>
          </ul>
          <p>Do not allow humans to read user data, unless:</p>
          <ul>
            <li>You have obtained and documented the user&rsquo;s explicit consent or affirmative agreement to view specific messages, files, or other data (for example, helping a user re-access the product or a service after having lost their password);</li>
            <li>The data (including derivations) is aggregated and anonymized and used for internal operations in accordance with applicable privacy and other jurisdictional legal requirements;</li>
            <li>It&rsquo;s necessary for security purposes (for example, investigating a bug or abuse); or,</li>
            <li>To comply with applicable laws and/or regulations.</li>
          </ul>
          <p>All other transfers, uses, or sale of user data is completely prohibited, including:</p>
          <ul>
            <li>Transferring or selling user data to third parties like advertising platforms, data brokers, or any information resellers.</li>
            <li>Transferring, selling, or using user data for serving ads, including retargeting, personalized or interest-based advertising.</li>
            <li>Transferring, selling, or using user data to determine credit-worthiness or for lending purposes.</li>
            <li>Transferring, selling, or using user data to create, train, or improve a machine learning or artificial intelligence model beyond that specific user&rsquo;s personalized model for the appropriate use case or user-facing feature.</li>
          </ul>
        </blockquote>
        <h3>Storage and removal</h3>
        <p>
          Gmail excerpts are stored only as part of the answers that cite them, until you delete that conversation or
          your account. Disconnecting Gmail in Traceback asks Google to revoke our access and deletes our tokens. You can
          also remove Traceback&rsquo;s access at any time in your{" "}
          <Ext href={GOOGLE_PERMISSIONS_URL}>Google Account connections</Ext>.
        </p>
      </>
    ),
  },
  {
    id: "notion-atlassian-data",
    title: "Notion and Atlassian data",
    body: (
      <>
        <p>We apply the same rules to the data we receive from Notion and from Atlassian (Jira):</p>
        <ul>
          <li>We use it only to answer the questions you ask in Traceback.</li>
          <li>
            We share it only with the services that make that possible (OpenAI and our infrastructure providers), for
            security, to comply with the law, or in a merger or sale after asking you first.
          </li>
          <li>We never sell it, use it for advertising, or use it to train any AI or machine-learning model.</li>
          <li>
            No human reads it, except with your explicit consent, when necessary for security (such as investigating a
            bug or abuse), or to comply with the law.
          </li>
        </ul>
        <p>
          Disconnecting Notion asks Notion to revoke our access and deletes our tokens. Atlassian offers apps no way to
          revoke their own access, so disconnecting Jira deletes our tokens and you should also remove Traceback from{" "}
          <Ext href={ATLASSIAN_APPS_URL}>your Atlassian connected apps</Ext>.
        </p>
      </>
    ),
  },
  {
    id: "cookies",
    title: "Cookies",
    body: (
      <>
        <p>We use no advertising or analytics cookies, and no third-party cookies. The cookies we set are:</p>
        <ul>
          <li>
            <strong>Session cookies</strong> (essential): one keeps you signed in for 15 minutes at a time and one
            renews that for up to 30 days. Both are HTTP-only (page scripts cannot read them) and, in production, sent
            only over HTTPS.
          </li>
          <li>
            <strong>Sign-in flow cookies</strong> (essential): short-lived cookies that tie a Google sign-in or a source
            connection to the browser that started it; they are cleared when the flow ends.
          </li>
          <li>
            <strong>Layout preferences</strong>: two cookies that remember the width of the sidebar and whether it is
            open. Your light or dark theme choice is kept in your browser&rsquo;s local storage.
          </li>
        </ul>
      </>
    ),
  },
  {
    id: "retention",
    title: "Retention and deletion",
    body: (
      <>
        <ul>
          <li>
            Your account, conversations and connections are kept until you delete them. Deleting a conversation deletes
            its messages and the source excerpts saved with them.
          </li>
          <li>Memories about projects expire after 90 days; other memories are kept until replaced or until you delete your account.</li>
          <li>Ended sessions are removed after 30 days, and every session after 91 days at most.</li>
          <li>Search results are cached for 60 seconds; rate-limit counters last at most 24 hours.</li>
          <li>Finished background job records are removed after 7 days; failed ones, which hold IDs only, are kept for investigation.</li>
          <li>Database backups are kept for: <Fact name="BACKUP_RETENTION" />.</li>
          <li>Traces are kept for: <Fact name="LOG_RETENTION" />.</li>
          <li>OpenAI may keep request data for up to 30 days (see <a href="#ai-processing">AI processing</a>).</li>
        </ul>
        <h3>Deleting your account</h3>
        <p>
          You can delete your account in <strong>Settings → Security</strong>, confirming with your password or a code
          we email you. Deletion happens immediately, in this order: we ask Google and Notion to revoke our access,
          end all your sessions, send you a confirmation email, and then delete your account together with all your
          conversations, messages, saved sources, memories, connections and tokens, sessions and codes in a single
          step. Cached search results are cleared at the same time. What remains afterwards is only what is listed
          above as kept outside our live database: backups and traces until they age out, failed job records holding
          IDs only, and OpenAI&rsquo;s abuse-monitoring logs.
        </p>
      </>
    ),
  },
  {
    id: "security",
    title: "Security",
    body: (
      <ul>
        <li>Read-only permissions for Gmail, Notion and Jira.</li>
        <li>Connection tokens and cached search results are encrypted at rest; tokens are refreshed under a lock and replaced when a provider rotates them.</li>
        <li>Passwords are hashed with bcrypt; refresh tokens, links and codes are stored only as hashes, and short codes with a keyed hash.</li>
        <li>Sign-in tokens live in HTTP-only cookies and never reach page scripts; the chat connection uses a one-time ticket and only accepts our own web origin.</li>
        <li>Each connection flow uses a single-use state bound to your account and the service, and Google connections use PKCE.</li>
        <li>Rate limits on sign-in, sign-up, codes, account deletion and questions, keyed by hashed identifiers.</li>
        <li>You can sign out of every device at once from Settings.</li>
        <li>Our logs and traces never contain message, email, page or ticket text, or your search terms.</li>
      </ul>
    ),
  },
  {
    id: "age",
    title: "Minimum age",
    body: <p>Traceback is for people aged 18 or over. Do not create an account if you are younger.</p>,
  },
  {
    id: "your-rights",
    title: "Your rights",
    body: (
      <>
        <p>
          Depending on where you live, for example under India&rsquo;s Digital Personal Data Protection Act, 2023 or the
          EU and UK GDPR, you may have the right to access your data, correct it, delete it, receive a copy, object to
          or restrict its use, withdraw consent, and complain to a data protection authority.
        </p>
        <ul>
          <li>In the app: delete conversations, disconnect sources, change your password, sign out everywhere, or delete your account.</li>
          <li>
            For anything else, including a copy of your data or your memories, write to{" "}
            <Fact name="PRIVACY_CONTACT_EMAIL" email />. This address also handles complaints and grievances.
          </li>
        </ul>
      </>
    ),
  },
  {
    id: "changes",
    title: "Changes to this policy",
    body: (
      <p>
        When we change this policy we publish the new version here with a new version number and date. If a change is
        significant, we will email you before it takes effect. If we ever want to use Google, Notion or Atlassian data in
        a new way, we will ask for your consent first.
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

export default function PrivacyPage() {
  return (
    <LegalPage
      title="Privacy Policy"
      version={PRIVACY_VERSION}
      updated={PRIVACY_UPDATED}
      summaryTitle="What we do with your data"
      summary={summary}
      sections={sections}
    />
  );
}
