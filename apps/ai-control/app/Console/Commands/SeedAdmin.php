<?php

namespace App\Console\Commands;

use App\Models\User;
use App\Services\AccountAudit;
use App\Support\Audit;
use Illuminate\Console\Command;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Hash;
use Illuminate\Support\Facades\Validator;

class SeedAdmin extends Command
{
    /**
     * The name and signature of the console command.
     *
     * @var string
     */
    protected $signature = 'app:seed-admin';

    /**
     * The console command description.
     *
     * @var string
     */
    protected $description = 'Create or update the panel operator account from ADMIN_EMAIL/ADMIN_PASSWORD (FR-022)';

    public function handle(AccountAudit $audit): int
    {
        $email = env('ADMIN_EMAIL');
        $password = env('ADMIN_PASSWORD');

        if (! $email || ! $password) {
            $this->error('ADMIN_EMAIL and ADMIN_PASSWORD must both be set in the environment. No default account ships.');

            return self::FAILURE;
        }

        $validator = Validator::make(
            ['email' => $email],
            ['email' => ['required', 'email']],
        );

        if ($validator->fails()) {
            $this->error("ADMIN_EMAIL \"{$email}\" is not a valid email address.");

            return self::FAILURE;
        }

        // PF-M3.2 (E1, E2, E4): the account and its events are saved together or not at all.
        $existed = DB::transaction(function () use ($email, $password, $audit): bool {
            $before = User::where('email', $email)->lockForUpdate()->first()?->only(['name', 'email']);

            $user = User::updateOrCreate(
                ['email' => $email],
                [
                    'name' => 'Admin',
                    'password' => Hash::make($password),
                    'is_panel_operator' => true,
                ],
            );

            if ($before === null) {
                $audit->created($user, null);

                return false;
            }
            $audit->updated($user, null, $before);
            Audit::record('password.changed', null, null, 'system', 'user', $user->getKey(), []);

            return true;
        });

        $this->info($existed
            ? "Updated the password for existing operator account \"{$email}\"."
            : "Created operator account \"{$email}\".");

        return self::SUCCESS;
    }
}
