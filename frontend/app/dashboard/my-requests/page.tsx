import MyRequestsClient from "./_client";

// The tab (?tab=leave, ...) is read by the client itself, so it follows the address on a refresh and when a tab is picked.
export default function MyRequestsPage() {
  return <MyRequestsClient />;
}
