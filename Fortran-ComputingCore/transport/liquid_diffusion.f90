module liquid_diffusion
  use kinds, only: dp
  implicit none
  private
  public :: scale_liquid_diffusivity, effective_liquid_diffusivity
contains
  elemental pure function scale_liquid_diffusivity(d_reference, reference_temperature, &
                                                    reference_viscosity, temperature, viscosity) result(d_bulk)
    real(dp), intent(in) :: d_reference, reference_temperature, reference_viscosity
    real(dp), intent(in) :: temperature, viscosity
    real(dp) :: d_bulk
    d_bulk = d_reference*(temperature/reference_temperature)*(reference_viscosity/viscosity)
  end function scale_liquid_diffusivity

  elemental pure function effective_liquid_diffusivity(d_reference, reference_temperature, &
                                                        reference_viscosity, temperature, viscosity, &
                                                        porosity, tortuosity) result(deff)
    real(dp), intent(in) :: d_reference, reference_temperature, reference_viscosity
    real(dp), intent(in) :: temperature, viscosity, porosity, tortuosity
    real(dp) :: deff
    deff = porosity/tortuosity * scale_liquid_diffusivity( &
      d_reference, reference_temperature, reference_viscosity, temperature, viscosity)
  end function effective_liquid_diffusivity
end module liquid_diffusion
