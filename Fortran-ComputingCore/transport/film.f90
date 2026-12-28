module film
  use kinds, only: dp
  implicit none
  private
  public :: film_conductance, film_surface
contains
  ! Two resistances in series. h = D_eff / distance to the outer face.
  elemental pure real(dp) function film_conductance(h, km) result(g)
    real(dp), intent(in) :: h, km
    g = min(h,km)/(1.0_dp + min(h,km)/max(h,km))
  end function

  elemental pure real(dp) function film_surface(cell, bulk, h, km) result(cs)
    real(dp), intent(in) :: cell, bulk, h, km
    ! Convex interpolation without subtracting nearly equal concentrations.
    real(dp) :: ratio
    if (km > h) then
      ratio = h/km
      cs = (bulk + ratio*cell)/(1.0_dp+ratio)
    else
      ratio = km/h
      cs = (cell + ratio*bulk)/(1.0_dp+ratio)
    end if
  end function
end module film
