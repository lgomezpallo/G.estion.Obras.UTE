# Referencia funcional verificada — planilla de obras 30/10/2026

**Fuente examinada:** `Seguimiento_Integral_Obras_y_Personal_30-10_rotaciones.xlsx`, archivo real del usuario (Library). **No se importó ni se copió ningún registro a G.O.**

La versión examinada contiene **24 hojas**, no las 18 históricas ni las 22 de la versión del 26/10. La estructura es una referencia para interpretar consultas y novedades por chat; no justifica nuevas tablas sin auditar primero las existentes en PostgreSQL.

## Hojas comprobadas

1. OBRAS
2. PARTE DIARIO
3. PERMISOS
4. MOVIMIENTOS
5. RESUMEN
6. RECURSOS
7. VALLADOS
8. FUNDICION
9. ACTIVIDADES EXTERNAS
10. INCIDENCIAS
11. NOTAS ACTUALIZACION
12. PERSONAL UTE
13. ROTACIONES PERSONAL
14. EXTRAS CANALETAS
15. CONTROL SUMIDEROS
16. REGLAS DE CONTROL
17. PENDIENTES DE VERIFICAR
18. INDICE INTEGRAL
19. CRONOLOGIA 20-21 OCT
20. CRONOLOGIA 22-24 OCT
21. NOVEDADES 22-24 OCT
22. PLANIFICACION 25-27 OCT
23. Mediciones obra
24. Asfalto 1093

## Campos observados (solo nombres de columnas)

- **OBRAS** (encabezado en fila 3): Pto., Dirección, Contratista, Puntero, Estado, Permiso vigente, Vence, Requiere asfalto, Juntas con brea líquida, Demarcación horizontal.
- **PARTE DIARIO** (fila 3): Fecha, Pto., Dirección, Contratista, Puntero, Personal, Estado del día, Trabajo ejecutado, Observaciones, Dotación / recurso compartido.
- **PERMISOS** (fila 3): Pto., Dirección / alcance, ID permiso, Fecha inicio permiso, Fecha fin permiso, Estado / nota.
- **MOVIMIENTOS** (fila 3): Fecha, Contratista origen, Contratista destino, Recurso / equipo, Motivo, Observaciones.
- **VALLADOS**: Pto., Dirección, Contratista, Finalización, Retiro previsto / realizado, Estado del vallado, Observación / fecha efectiva.
- **FUNDICION**: Pto., Dirección, Movimiento, Tipo de fundición, Elemento, Cantidad, Clasificación / Procedencia.
- **PERSONAL UTE**: Trabajador, Función, Grupo extra canaletas, Puede manejar, Observaciones.
- **ROTACIONES PERSONAL**: Fecha, Actividad, Trabajador, Destino, Estado, Observaciones.
- **EXTRAS CANALETAS**: Fecha, Tarea, Grupo, Integrantes, Horario previsto, Estado, Observación.
- **Mediciones obra**: Presupuesto, Dirección, Contratista, Fecha medición, Concepto, Tramo/elemento, Cantidad, Unidad, Largo m, Ancho m, Alto m, Diámetro mm, Cantidad tubos, Tapada inicial m, Tapada final m, Material, Condición, Observaciones.
- **Asfalto 1093**: Sector, Longitud m, Ancho inicial m, Ancho final m, Superficie m², Criterio.

## Reglas de migración

- **No importar octubre** sin autorización explícita. Tampoco usar valores de ejemplo como hechos oficiales.
- **No crear un segundo motor ni tablas paralelas** para cada hoja: el chat de IAchat es compartido y G.O. conserva sus tablas existentes, metadatos JSONB y decisiones confirmadas.
- Conservar la diferencia entre **previsto, realizado, cancelado y no confirmado**, y las versiones de correcciones.
- La relación de un PDF con una obra exige evidencia y aprobación, no inferencia automática.
- El archivo es una **referencia funcional**, no el estado actual de producción.
