<?php

namespace Tests\Feature\Concerns;

use App\Models\AuditEvent;
use App\Models\Tenant;
use App\Models\User;
use App\Support\Audit;
use Illuminate\Support\Carbon;

/** Audit events for the two histories (PF-M3.2), written by `Audit` as the panel writes them. */
trait SeedsAuditEvents
{
    /** @param array<string, mixed> $metadata */
    protected function event(
        string $action,
        ?Tenant $tenant = null,
        ?User $actor = null,
        array $metadata = [],
        ?string $subjectType = null,
        ?int $subjectId = null,
        string $kind = 'user',
        ?string $at = null,
    ): AuditEvent {
        if ($at === null) {
            return Audit::record($action, $tenant?->getKey(), $actor, $kind, $subjectType, $subjectId, $metadata);
        }

        // `Audit` has no time argument, because the panel never writes an event of another time.
        return AuditEvent::forceCreate([
            'tenant_id' => $tenant?->getKey(), 'actor_user_id' => $actor?->getKey(), 'actor_kind' => $kind,
            'action' => $action, 'subject_type' => $subjectType, 'subject_id' => $subjectId,
            'metadata' => (object) $metadata, 'occurred_at' => Carbon::parse($at)->utc(),
        ]);
    }

    /** A person with a name, and an address that no page may show. */
    protected function person(string $name): User
    {
        return User::factory()->create(['name' => $name, 'email' => 'hidden-'.bin2hex(random_bytes(6)).'@example.test']);
    }

    /** The page's text without its markup, so a sentence can be compared as it is read. */
    protected function textOf(string $html): string
    {
        $html = preg_replace('~<(script|style)\b.*?</\1>~s', '', $html);

        return trim(preg_replace('~\s+~u', ' ', html_entity_decode(strip_tags($html), ENT_QUOTES)));
    }
}
