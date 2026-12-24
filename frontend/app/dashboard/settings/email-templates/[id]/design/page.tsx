"use client"

import { useParams, useRouter } from "next/navigation"
import EmailLayoutDesigner from "../../_components/EmailLayoutDesigner"

// The same designer the template editor shows in its "Layout design" tab, kept as a page so old links still work.
export default function EmailDesignBuilderPage() {
  const router = useRouter()
  const params = useParams<{ id: string }>()
  return <EmailLayoutDesigner templateId={Number(params.id)} onBack={() => router.push("/dashboard/settings/email-templates")} />
}
