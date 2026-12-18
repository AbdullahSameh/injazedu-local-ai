<?php

namespace App\Support;

use App\Models\AuditEvent;
use App\Models\Capability;
use App\Models\User;
use InvalidArgumentException;

final class Audit
{
    /** U3 permits known keys only. A lowercase name could also pass a syntax check. */
    private const STRING_VALUES = [
        'panel' => ['admin', 'inbox'],
        'role' => ['owner', 'admin', 'agent'],
        'from' => ['owner', 'admin', 'agent'],
        'to' => ['owner', 'admin', 'agent'],
    ];

    private static function validValue(string $key, mixed $value): bool
    {
        if ($key === 'capability') {
            $attributes = request()->attributes;
            if (! $attributes->has('audit.capability_keys')) {
                $attributes->set('audit.capability_keys', Capability::pluck('key')->all());
            }

            return in_array($value, $attributes->get('audit.capability_keys'), true);
        }

        if (isset(self::STRING_VALUES[$key])) {
            return in_array($value, self::STRING_VALUES[$key], true);
        }

        return is_int($value) || is_bool($value);
    }

    public static function record(
        string $action,
        ?int $tenantId,
        ?User $actor,
        string $actorKind,
        ?string $subjectType,
        ?int $subjectId,
        array $metadata,
    ): AuditEvent {
        foreach ($metadata as $key => $value) {
            if (! is_string($key) || ! preg_match('/^[a-z_]+$/D', $key)
                || ! self::validValue($key, $value)) {
                throw new InvalidArgumentException('Invalid audit metadata.');
            }
        }

        $event = new AuditEvent;
        $event->tenant_id = $tenantId;
        $event->actor_user_id = $actor?->getKey();
        $event->actor_kind = $actorKind;
        $event->action = $action;
        $event->subject_type = $subjectType;
        $event->subject_id = $subjectId;
        // Even empty metadata must encode as a JSON object.
        $event->metadata = (object) $metadata;
        $event->saveOrFail();

        return $event;
    }
}
