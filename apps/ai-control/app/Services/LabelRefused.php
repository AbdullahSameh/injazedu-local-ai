<?php

namespace App\Services;

use DomainException;

/** A round or a label the rules refuse (DE-M1a), with a message for the person. It never says whether a forged id exists. */
final class LabelRefused extends DomainException {}
