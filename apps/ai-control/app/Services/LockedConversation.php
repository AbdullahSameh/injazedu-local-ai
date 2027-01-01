<?php

namespace App\Services;

use App\Support\Permission;

/** A conversation while one person acts in it, with what was true when `InboxRules` locked it (CM-M3). */
final readonly class LockedConversation
{
    /** @param list<string> $permissions what the person holds in this organisation now */
    public function __construct(
        public int $id,
        public ?int $holderId,
        private int $actorId,
        private array $permissions,
    ) {}

    public function may(Permission $permission): bool
    {
        return in_array($permission->value, $this->permissions, true);
    }

    /** H3: theirs, nobody's, or they may act for others. */
    public function isTheirTurn(): bool
    {
        return $this->holderId === null || $this->holderId === $this->actorId || $this->may(Permission::InboxAssign);
    }
}
