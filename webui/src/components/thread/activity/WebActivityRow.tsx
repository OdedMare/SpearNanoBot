import { ActivityStep, type ActivityStepTone } from "@/components/thread/activity/ActivityStep";
import { cn } from "@/lib/utils";

interface WebActivityRowProps {
  action?: string;
  title: string;
  href: string;
  displayUrl: string;
  active?: boolean;
  tone?: ActivityStepTone;
  animateEnter?: boolean;
  enterDelay?: number;
}

export function WebActivityRow({
  action,
  title,
  href,
  displayUrl,
  active = false,
  tone = active ? "active" : "neutral",
  animateEnter = false,
  enterDelay = 0,
}: WebActivityRowProps) {
  return (
    <ActivityStep
      showMarker={false}
      active={active}
      tone={tone}
      animateEnter={animateEnter}
      enterDelay={enterDelay}
      className="text-[12px]"
      label={(
        <a
          href={href}
          target="_blank"
          rel="noreferrer noopener"
          aria-label={action ? `${action} ${title}` : `${title}, ${displayUrl}`}
          className="group/weblink relative flex min-w-0 items-center gap-1.5 overflow-hidden font-normal transition-colors duration-150"
        >
          {action ? (
            <span className={cn("shrink-0", tone === "error" ? "text-destructive/85" : "text-muted-foreground")}>
              {action}
            </span>
          ) : null}
          <span className="min-w-0 truncate text-foreground/85 group-hover/weblink:text-content-link">
            {title}
          </span>
        </a>
      )}
      contentClassName="overflow-hidden"
    />
  );
}
