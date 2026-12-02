import { LostPage } from "@/components/feedback/lost-page";

export default function ConversationNotFound() {
  return (
    <LostPage
      title="Conversation not found (404)"
      banner={["Conversation not found", "Poof", "Error 404", "Nobody saw anything"]}
      headline="This conversation was deleted or never existed."
      joke="It vanished like the last slice of pizza at a party. Everyone swears they didn't take it."
      primary={{ label: "Start a new chat", href: "/chat" }}
    />
  );
}
