<?php

namespace App\Services;

use DomainException;

/** A feature switch that the rules refuse (PF-M3.1 T962, F3). */
final class FeatureRefused extends DomainException {}
