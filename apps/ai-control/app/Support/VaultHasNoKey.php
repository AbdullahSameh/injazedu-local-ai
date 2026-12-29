<?php

namespace App\Support;

use DomainException;

/** The server has no key for one of the services that need this secret, so nothing may be stored (PF-M4b FR-1416). */
final class VaultHasNoKey extends DomainException {}
