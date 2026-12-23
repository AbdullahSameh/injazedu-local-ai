<?php

namespace App\Policies;

use App\Models\User;
use Illuminate\Database\Eloquent\Model;

/**
 * The shape of every screen policy (PF-M3.1 T931, X2). A screen is seen with one permission and changed with
 * another, and each is asked through `$user->can()`, which `Gate::before` sends to OrganisationAccess. A
 * policy never reads a role. Delete, restore and reorder are refused unless a policy says otherwise, because the
 * panel has none of them today. Filament's strict authorization needs every one of these methods to exist.
 */
abstract class ScreenPolicy
{
    /** The permission to see the screen, or the ability `platform`. */
    abstract protected function see(): string;

    /** The permission to create and edit, or null when the panel never does. */
    protected function change(): ?string
    {
        return null;
    }

    public function viewAny(User $user): bool
    {
        return $user->can($this->see());
    }

    public function view(User $user, Model $record): bool
    {
        return $user->can($this->see());
    }

    public function create(User $user): bool
    {
        return $this->change() !== null && $user->can($this->change());
    }

    public function update(User $user, Model $record): bool
    {
        return $this->change() !== null && $user->can($this->change());
    }

    public function delete(User $user, Model $record): bool
    {
        return false;
    }

    public function deleteAny(User $user): bool
    {
        return false;
    }

    public function restore(User $user, Model $record): bool
    {
        return false;
    }

    public function restoreAny(User $user): bool
    {
        return false;
    }

    public function forceDelete(User $user, Model $record): bool
    {
        return false;
    }

    public function forceDeleteAny(User $user): bool
    {
        return false;
    }

    public function reorder(User $user): bool
    {
        return false;
    }

    public function replicate(User $user, Model $record): bool
    {
        return false;
    }
}
