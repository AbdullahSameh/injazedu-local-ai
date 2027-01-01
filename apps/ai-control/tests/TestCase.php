<?php

namespace Tests;

use App\Services\SignInStamp;
use App\Support\UploadRoom;
use Illuminate\Contracts\Auth\Authenticatable;
use Illuminate\Foundation\Testing\TestCase as BaseTestCase;

abstract class TestCase extends BaseTestCase
{
    /**
     * Amended by PF-M3.1 (2026-12-20), FR-953's third rule. A request made `actingAs` a person is made by someone who
     * passed the strongest method, so the sign-in rule (S8) does not interfere with tests of screens, roles and
     * isolation. The rule itself is tested in SignInLevelsTest, SignInSessionTest and the tests beside them, which set
     * `$stampsSessions` to false and hold the method themselves.
     */
    protected bool $stampsSessions = true;

    /** What a test does never depends on how full this computer's disk is. */
    protected function setUp(): void
    {
        parent::setUp();
        $this->app->instance(UploadRoom::class, new UploadRoom(0, 0));
    }

    public function actingAs(Authenticatable $user, $guard = null)
    {
        parent::actingAs($user, $guard);
        if ($this->stampsSessions) {
            $this->withSession([SignInStamp::SESSION_METHOD => 'app']);
        }

        return $this;
    }
}
