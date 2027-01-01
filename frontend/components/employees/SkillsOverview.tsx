"use client";

// Employee Skills, summed up above the two lists: how many skills there are, how much of the role they cover, what is missing, what to
// strengthen and what to learn next. It names only what is not in the lists, so no skill is shown twice. The role's skills are
// what is usual for the job title. A position may still have a list of its own in the database; no screen edits it since 2027-01-01.

import { useT } from "@/hooks/useI18n";
import type { SkillNeeds, SkillToDevelop } from "@/types/employeeSkill";

interface GroupProps {
  title: string;
  hint: string;
  tone: "missing" | "strengthen" | "next";
  skills: SkillToDevelop[];
}

const ICONS = { missing: "ti-alert-triangle", strengthen: "ti-trending-up", next: "ti-bulb" } as const;

function NeedGroup({ title, hint, tone, skills }: GroupProps) {
  const t = useT();
  if (skills.length === 0) return null;
  return (
    <div className={`skill-need is-${tone}`}>
      <h6><i className={`ti ${ICONS[tone]}`} aria-hidden="true" /> <span>{title}</span> <span className="skill-card-count">{skills.length}</span></h6>
      <p>{hint}</p>
      <ul>
        {skills.map(skill => (
          <li key={skill.skill_name}>
            <b>{skill.skill_name}</b>
            {skill.alternatives.length > 0 && <span>{t("or {skills}", { skills: skill.alternatives.join(", ") })}</span>}
            {skill.responsibility && <span>{t("for {responsibility}", { responsibility: skill.responsibility })}</span>}
            {skill.builds_on && <span>{t("goes well with {skill}", { skill: skill.builds_on })}</span>}
          </li>
        ))}
      </ul>
    </div>
  );
}

const RING_LENGTH = 2 * Math.PI * 27;

/** How much of the role is covered, as a ring; the same is said in words beside it. */
function CoverageRing({ needs }: { needs: SkillNeeds }) {
  if (needs.required_count === 0) return <i className="ti ti-target-arrow" aria-hidden="true" />;
  const share = Math.min(1, needs.met_count / needs.required_count);
  return (
    <div className={`skill-ring${share === 1 ? " is-full" : ""}`} aria-hidden="true">
      <svg viewBox="0 0 64 64">
        <circle cx="32" cy="32" r="27" />
        {share > 0 && <circle cx="32" cy="32" r="27" className="is-met" strokeDasharray={`${share * RING_LENGTH} ${RING_LENGTH}`} />}
      </svg>
      <b>{Math.round(share * 100)}%</b>
    </div>
  );
}

function CoverageText({ needs }: { needs: SkillNeeds }) {
  const t = useT();
  const { met_count: met, required_count: required } = needs;
  if (required === 0) return null;
  return (
    <p className="skill-coverage">
      {needs.source === "position"
        ? t("{met} of {required} required skills covered", { met, required })
        : t("{met} of {required} skills usual for this role covered", { met, required })}
    </p>
  );
}

function SourceNote({ needs }: { needs: SkillNeeds }) {
  const t = useT();
  if (needs.source === "position") return null;
  if (!needs.source) return <p className="skill-card-empty">{t("No position or job title is set, so skill gaps cannot be worked out yet.")}</p>;
  return <p className="skill-overview-note">{t("Compared with the skills usual for this job title.")}</p>;
}

interface Props {
  primaryCount: number;
  secondaryCount: number;
  needs: SkillNeeds;
}

export default function SkillsOverview({ primaryCount, secondaryCount, needs }: Props) {
  const t = useT();
  const { gaps, strengthen, next_steps: nextSteps } = needs;
  const isWritten = needs.source === "position";
  const isCovered = needs.required_count > 0 && gaps.length === 0 && strengthen.length === 0;
  return (
    <section className="skill-card skill-overview" aria-label={t("Skills summary")}>
      <header>
        <CoverageRing needs={needs} />
        <div>
          <h5>{t("Skills summary")}</h5>
          <CoverageText needs={needs} />
          <p>{needs.position && <>{needs.position} · </>}{t("{primary} primary and {secondary} secondary skills", { primary: primaryCount, secondary: secondaryCount })}</p>
        </div>
      </header>
      {isCovered && <p className="skill-covered"><i className="ti ti-circle-check" aria-hidden="true" /> {t("Every skill this role needs is covered.")}</p>}
      <div className="skill-need-groups">
        <NeedGroup title={t("Skill gaps")} tone="missing" skills={gaps}
          hint={isWritten ? t("Required for this role and not on the record yet.") : t("Usual for this job title and not on the record yet.")} />
        <NeedGroup title={t("To strengthen")} hint={t("Required for this role, but only a secondary skill so far.")} tone="strengthen" skills={strengthen} />
        <NeedGroup title={t("Development areas")} hint={t("Useful in this role, or a good next step from the skills on the record.")} tone="next" skills={nextSteps} />
      </div>
      <SourceNote needs={needs} />
    </section>
  );
}
