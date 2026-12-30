# PDF Privado

**Versión 1.1**

App de escritorio para Windows con herramientas PDF tipo iLovePDF, pero
**todo corre en tu computadora**: no sube tus archivos a ningún servidor,
no necesita internet y no tiene telemetría. Nombre provisional, fácil de
renombrar.

![Inicio de PDF Privado](docs/inicio.png)

![Firmar PDF](docs/firmar.png)

**¿Solo quieres el programa?** Descarga `PDF Privado.exe` desde la
pestaña **Releases** del repositorio (o compílalo tú, ver
[Generar el .exe](#generar-el-exe)). Es un solo archivo, sin instalador.
La primera vez Windows SmartScreen puede avisar porque no tiene firma
digital: «Más información → Ejecutar de todas formas». Es normal en
apps personales sin certificado.

## Novedades de la 1.1

- **Barra de scroll directa**: arrastrar la barra vertical del visor
  (Editar, Firmar, Recortar, Tapar, Marca de agua) responde 1:1 al
  ratón, pegada al cursor como en Word: suave = páginas suaves,
  rápido = rápido. La suavidad animada queda solo para la rueda.
- **Panel de hojas visible de primeras** en todas las herramientas
  que lo tienen, con su botón de mostrar/ocultar pegado al propio
  panel, a un lado. Solo se quita cuando tú lo pides (`Ctrl+B` o el
  botón) y al volver a abrir la herramienta aparece otra vez. En
  Firmar desapareció el recuadro «Página»: la firma va a la página
  que estás viendo.
- **Cuadrículas tipo explorador**: barra de scroll discreta pegada al
  borde derecho, marco de selección desde la izquierda o la derecha,
  y zoom continuo (`Ctrl`+rueda, `Ctrl`+`+`/`−`/`0` o el control)
  con miniaturas nítidas a cualquier tamaño y reacomodo en vivo.
- **Organizar mueve el bloque**: con varias hojas elegidas
  (`Ctrl`+clic, `Shift`+clic o marco), arrastrar una mueve el bloque
  completo conservando su orden; deshacer/rehacer lo cubre. Lo mismo
  en PDF a imágenes.
- **`Supr` para borrar** donde aplique: hojas en Organizar, archivos
  en Fusionar e Imágenes a PDF, elementos en Editar, firmas en
  Firmar, páginas de la salida en PDF a imágenes y desmarcar en
  Dividir. Con el foco en un campo de texto no se dispara.
- **Sin texto de arriba**: fuera la franja que explicaba cómo
  funciona cada herramienta; los avisos de error y el resultado se
  quedan. El espacio va al lienzo y la cuadrícula.
- **Paridad entre hermanas** (herencia/polimorfismo): lo que tiene
  una herramienta lo tienen sus parecidas. Deshacer/rehacer
  (`Ctrl+Z`/`Ctrl+Y`) ahora también en Fusionar, Imágenes a PDF,
  Dividir, PDF a imágenes y rectángulos de Tapar datos; clic
  derecho también en la lista de archivos, PDF a imágenes y
  Extraer imágenes.

## Novedades de la 1.0

- **Dividir como el explorador de archivos**: clic en una miniatura
  la marca o desmarca para extraer, `Ctrl`+clic suma sueltas,
  `Shift`+clic un rango, arrastrar desde una hoja la mueve de
  posición sin tocar su marca, y arrastrar desde un espacio vacío
  (o desde el margen) dibuja el marco que selecciona lo que toca.
  Selección y arrastre ya no se cancelan entre sí.
- **Sin efecto de recarga**: el texto informativo es fijo y al
  seleccionar solo cambian la palomita y el fondo de la miniatura,
  en el sitio. Nada se reconstruye ni empuja la cuadrícula.
- **Zoom en las cuadrículas**: en Organizar, Dividir, Fusionar,
  Imágenes a PDF y PDF a imágenes, `Ctrl`+rueda, `Ctrl`+`+`/`−`/`0`
  o el control discreto bajo la cuadrícula cambian el tamaño de
  las miniaturas; el tamaño se recuerda. Las cuadrículas tienen
  margen izquierdo igual al derecho, que además sirve para empezar
  el marco de selección desde cualquier lado.
- **Scroll tipo Word**: en Editar PDF, Firmar, Recortar, Tapar
  datos y Marca de agua el documento es continuo: la rueda mueve
  píxeles suaves sin saltos ni aterrizaje a mitad de la siguiente
  hoja, la barra de desplazamiento es proporcional a todo el
  documento, las hojas vecinas se pre-renderizan antes de llegar
  y mientras tanto se ve la hoja en blanco con sombra, nunca
  negro, ni al bajar rápido al final ni al volver a la página 1.

## Novedades de la 0.9

- **Arrastrar para reordenar en todas**: en Dividir, Fusionar,
  Imágenes a PDF, Organizar y PDF a imágenes agarras la miniatura o
  tarjeta desde todo su cuerpo, las demás se apartan en vivo
  mostrando el hueco donde caerá (efecto imán, con marco punteado)
  y sueltas donde quieras. El orden que dejas es el orden de
  salida. Si hay varios archivos elegidos en Fusionar/Imágenes a
  PDF, el bloque se mueve junto. Los iconos de subir/bajar se
  quedan como alternativa de un solo clic.
- **En Dividir, arrastrar mueve**: la selección de rango se hace
  arrastrando desde un espacio vacío entre miniaturas, y
  `Ctrl`+clic / `Shift`+clic siguen sumando sueltas y rangos. La
  hoja que mueves conserva su marca de elegida.
- **Un solo número**: fuera el doble número (posición junto a
  página) que desorientaba. Cada miniatura muestra solo su
  posición actual en el orden de salida, y se renumera al momento
  mientras arrastras: si la hoja que era la 5 pasa al primer
  lugar, muestra 1. En las listas de Fusionar/Imágenes a PDF el
  número va junto al nombre del archivo. La página original de
  cada hoja queda en el tooltip, sin un segundo número a la vista.
- **Deshacer/rehacer visibles en Organizar**: iconos dibujados con
  tooltip en el panel derecho, además de `Ctrl+Z` / `Ctrl+Y` /
  `Ctrl+Shift+Z` y las opciones en el clic derecho. Cubren
  reordenar arrastrando, subir/bajar, girar (también en bloque),
  duplicar, quitar hojas, restaurar todas y el orden escrito a
  mano. Los botones se deshabilitan cuando no hay nada que
  deshacer o rehacer.

## Novedades de la 0.8

- **Scroll continuo con hojas separadas** en Editar PDF, Firmar,
  Recortar, Tapar datos y Marca de agua: las hojas van una tras otra
  con separación y sombra, y la rueda desplaza de forma continua
  viendo salir una hoja y entrar la siguiente. La página actual es
  la que domina el centro; el indicador, la barra discreta y la
  miniatura del riel se sincronizan solos. Los elementos, firmas y
  zonas quedan pegados a su página: clic en otra hoja la vuelve la
  actual para editar ahí. Las hojas se renderizan solo cuando se
  ven, así que un PDF de 84+ páginas no se carga entero.
- **Firmar ya no bloquea**: tener una firma seleccionada no impide
  añadir otra. Subir, dibujar o escribir otra firma la **añade** a
  las que ya haya (cada una puede ser una imagen distinta), en vez
  de reemplazarlas. Clic en zona vacía o `Esc` deselecciona.
- **Fusionar e Imágenes a PDF sin panel izquierdo**: la tira central
  ya muestra el orden, así que el riel duplicado desapareció.
  Arrastrar archivos desde el explorador del sistema sobre la
  ventana, la zona punteada, la lista o la tira los añade en orden,
  con la zona resaltada al arrastrar encima. El panel derecho usa
  iconos (subir/bajar/quitar) con tooltip y la selección se
  sincroniza entre el centro y la lista en ambos sentidos.
- **Organizar en cuadrícula**: las hojas salen en cuadrícula al
  centro, varias por fila según el ancho, con su número debajo.
  Arrastre imán en un solo gesto desde toda la miniatura, clic
  derecho para girar/duplicar/quitar y panel derecho limpio con
  iconos. Doble clic o el icono de expandir abre la hoja en grande
  (pantalla completa discreta, con zoom y navegación); el mismo
  botón o `Esc` regresa a la cuadrícula conservando orden y
  selección.
- **Opciones avanzadas honestas**: la selección de páginas
  (Dividir y PDF a imágenes), la página de la firma, el tamaño de
  página (Imágenes a PDF) y los DPI ya no se esconden tras el
  desplegable: son opciones simples y van visibles. Solo quedan
  plegados el orden/rotaciones en texto de Organizar y los
  porcentajes exactos de Recortar, porque duplican el arrastre y
  las asas y solo sirven para afinar.
- **Selección múltiple con ratón y teclado**: en Dividir, arrastra
  sobre las miniaturas para elegir un rango de un tajo, `Ctrl`+clic
  suma o quita páginas sueltas, `Shift`+clic elige un rango,
  `Ctrl+A` todas y `Esc` limpia; el resultado respeta esa
  selección. El mismo patrón en Organizar (girar/quitar en bloque),
  en Fusionar/Imágenes a PDF (archivos) y en las listas de
  elementos de Editar/Firmar. Clic derecho también en
  Fusionar/Imágenes a PDF/Dividir.
- **Responsiva en pantalla dividida y cuartos**: la ventana baja
  hasta 640×480; en media pantalla (960×1080) y en un cuarto
  (960×540, 800×600) el panel de opciones se estrecha, el
  encabezado suelta lo accesorio, la cuadrícula de inicio refluye
  (4→3→2→1 columnas) y nada queda cortado ni encimado.
- **Panel izquierdo desplegable**: el icono de panel del encabezado
  muestra u oculta el riel de páginas según lo necesites
  (`Ctrl+B`; en Editar PDF `Ctrl+\`, porque `Ctrl+B` es negrita).
  La preferencia se recuerda entre sesiones y el centro aprovecha
  el espacio al ocultarlo. En ventana pequeña arranca oculto si
  nunca lo has ajustado a mano.

## Novedades de la 0.7

- **Guardar con el explorador de archivos**: el botón principal de
  cada herramienta abre el explorador del sistema con la carpeta y el
  nombre recomendados (junto al original, con sufijo de la
  herramienta, p. ej. `Tigres_firmado.pdf`), y tú decides al final.
  Desapareció el apartado «Se guardará como / Cambiar…». Si cancelas
  el explorador no se procesa nada y no pierdes tu trabajo. En las
  salidas de varias imágenes eliges la carpeta destino. `Ctrl+S`
  abre el mismo explorador.
- **Resaltar texto en Editar PDF** (icono de resaltador o tecla
  `H`): arrastras sobre el texto y el resaltado translúcido se
  ajusta a las líneas reales; amarillo por defecto, con verde, rosa
  y azul en la fila contextual. Se guarda como anotación Highlight
  de verdad, aparece en la lista de elementos y se elimina/deshace
  como los demás. Sin texto (escaneo) queda como rectángulo libre.
- **Giro libre tipo Word**: el elemento o firma elegidos muestran un
  asa circular sobre el borde superior; arrastrándola giras a
  cualquier ángulo, con los grados visibles mientras giras y
  `Shift` ajustando a pasos de 15°. El clic derecho «Girar 90°» y
  la tecla `R` se quedan como atajo rápido. El ángulo se guarda de
  verdad en el PDF (texto, imagen, forma, dibujo, resaltado y firma).
- **Miniaturas sin tope**: un PDF de 84 páginas muestra las 84 en el
  riel (antes 60), y lo mismo en Separar, Organizar, PDF a imágenes
  e Imágenes a PDF. Cada miniatura se renderiza solo cuando se ve,
  así que no se tarda ni se gasta memoria con documentos grandes.
  Solo la vista previa de Extraer imágenes sigue mostrando 24 (la
  extracción sí saca todas), porque previsualizarlas exige
  descomprimirlas.
- **Scroll suave y ubicación clara**: la rueda desplaza con
  inercia/easing en vez de saltos, al cambiar de página la nueva
  entra desde arriba (nunca a mitad del texto) y aparece un
  indicador flotante «Página X de N» que se desvanece. La miniatura
  elegida se mantiene visible en el riel.
- **Barra de zoom discreta**: más pequeña (botones de 40 px) y
  semitransparente en reposo para no tapar el texto; se vuelve
  opaca al pasar el ratón, al enfocarla o al usarla, y vuelve a
  reposo sola. No se oculta del todo: depender solo del hover
  escondería la función.

## Novedades de la 0.6

- **Scroll en las hojas**: la rueda del ratón desplaza la página
  cuando no cabe (zoom o ajustar al ancho), con barra de
  desplazamiento visible a la derecha/abajo que también se puede
  arrastrar. `Shift` + rueda desplaza en horizontal y `Ctrl` + rueda
  sigue siendo zoom. Si la hoja cabe completa, la rueda pasa de
  página. El riel de miniaturas también tiene su barra cuando hay
  muchas páginas.
- **Texto editable directamente sobre el cuadro** (Editar PDF): clic
  y arrastrar mueve el cuadro, doble clic edita el texto ahí mismo
  (también el texto que ya trae el documento) y un cuadro nuevo
  aparece en azul listo para escribir. `Enter` o clic fuera confirma,
  `Esc` cancela (en un cuadro recién creado sin escribir, lo elimina;
  confirmar vacío también). Ya no hay campo de texto en Propiedades:
  era duplicación.
- **Iconos en vez de palabras** en las barras de Editar PDF y Firmar
  (mano, texto, imagen, lápiz, formas, subir/dibujar/escribir firma),
  con tooltip y atajo. Las palabras quedan donde el icono no se
  entiende solo: botón grande de guardar, menús y lista de elementos.
- **Editar PDF y Firmar más limpios**: barra superior de iconos de
  modos y segunda fila contextual que cambia según la herramienta o
  el elemento elegido (texto: tipografía, tamaño, **B**/*I*/U,
  alineación, color; dibujo y formas: tipo, color, grosor). Panel
  derecho con la lista de elementos agrupada por página, eliminar por
  elemento y «Eliminar todos». Añadir imagen (y subir firma) abre
  directamente el explorador de archivos del sistema.
  Negrita, cursiva, subrayado y alineación se guardan de verdad en
  el PDF.
- **Corregido el bug de la primera firma**: al borrar la única firma,
  la vista previa la recreaba porque la lista quedaba vacía, así que
  no se podía quitar. Ahora cualquier firma se elimina por clic
  derecho, `Supr` o el botón de su fila en la lista, y guardar sin
  firmas avisa en vez de inventar una.
- **Más atajos de ratón y teclado**:

  | Atajo | Acción |
  |---|---|
  | Doble clic en un texto | Editarlo sobre el cuadro |
  | Rueda | Desplazar la hoja (o pasar de página si cabe) |
  | `Shift` + rueda | Desplazar en horizontal |
  | Botón central + arrastrar | Desplazar la hoja (paneo) |
  | `Alt` + arrastrar elemento/firma | Duplicarlo al soltar |
  | `Shift` + arrastrar | Mover en línea recta |
  | `Ctrl+Z` / `Ctrl+Y` | Deshacer / rehacer (Editar y Firmar) |
  | `Ctrl+S` | Guardar cambios |
  | `Ctrl+A` | Elegir todos los elementos/firmas de la lista |
  | `Inicio` / `Fin` | Primera / última página |
  | `V` `T` `I` `D` `F` | Modos: seleccionar, texto, imagen, dibujar, formas |
  | `Ctrl+B` / `Ctrl+I` / `Ctrl+U` | Negrita / cursiva / subrayado |
  | `Supr`, `Ctrl+D`, `Ctrl+C/V`, `R`, flechas, `Esc`, `RePág`/`AvPág`, `Ctrl` + `+`/`−`, `Ctrl+0` | Como en la 0.5 |

  Mientras escribes en un cuadro de texto o un campo, los atajos de
  elemento no se disparan (solo `Enter` confirma y `Esc` cancela).

## Novedades de la 0.5

- **Organizar: agarrar la hoja completa, en un solo movimiento**. La
  miniatura se arrastra desde todo el dibujo de la hoja, no solo desde
  el bloque con el número, y sin clic previo de selección: presionas,
  arrastras y sueltas (un clic simple sigue solo seleccionando). El
  cursor es de mano sobre la miniatura y el efecto imán no cambió.
- **La barra del visor solo aparece con un PDF cargado**. Sin archivo
  ya no se ve (antes se bugeaba); aparece al cargar el PDF en Editar
  PDF, Firmar, Organizar, Recortar márgenes, Tapar datos y Marca de
  agua, y desaparece si quitas el archivo.
- **Cambiar de página ya es confiable, también en Firmar**. La causa
  era que las flechas de la barra cambiaban la página interna pero no
  el campo «página» de las opciones, y la vista previa volvía a leer
  ese campo viejo y regresaba. Ahora flechas, campo «X / N» y
  miniaturas quedan siempre sincronizados (en Organizar la barra
  navega por la posición en el nuevo orden).
- **Un solo botón de ajustar, dos estados**: ajustado a la página ⇄
  ajustado al ancho. El icono muestra el estado actual (esquinas =
  página, flecha horizontal = ancho) y el tooltip dice a cuál pasa
  con el siguiente clic. Sin botones extra.
- **Clic derecho en los elementos** (selecciona primero y abre el
  menú): en Editar PDF, Girar 90°, Duplicar, Copiar, Pegar, Traer al
  frente, Enviar atrás y Eliminar; en Firmar, Girar 90°, Duplicar
  firma (puedes poner varias firmas en la misma página), Copiar,
  Pegar y Quitar firma; en Organizar, Girar hoja, Duplicar hoja,
  Subir, Bajar y Quitar hoja. Girar se guarda de verdad en el PDF:
  texto, imagen, formas y dibujo a mano quedan girados al guardar.
- **Atajos de teclado** (visibles en el menú contextual; no se
  disparan mientras escribes en un campo):

  | Atajo | Acción |
  |---|---|
  | `Supr` | Eliminar elemento / quitar firma u hoja |
  | `Ctrl+D` | Duplicar |
  | `Ctrl+C` / `Ctrl+V` | Copiar / pegar elemento o firma |
  | `R` | Girar 90° |
  | Flechas | Mover el elemento o la firma 1 pt (`Shift` = 10 pt) |
  | `Esc` | Deseleccionar |
  | `RePág` / `AvPág` | Página anterior / siguiente |
  | `Ctrl` + `+` / `−` | Zoom |
  | `Ctrl+0` | Alternar ajustar página / ancho |

## Correcciones de la 0.4.1

- **La firma y los elementos se vuelven a mover**: una línea errónea
  en el clic del lienzo tronaba el arrastre, así que la firma quedaba
  fija y solo cambiaba con la barra de tamaño (también afectaba a las
  asas de recorte y al rectángulo de tapar datos). Ahora la firma y
  cada elemento de Editar PDF se arrastran libremente por la hoja, a
  cualquier zoom, y se redimensionan tirando de su esquina, con la
  proporción conservada en imágenes y firma. La barra/slider de tamaño
  y el campo de ancho en cm se quitaron por duplicar la esquina: queda
  solo el dato «Tamaño: X cm», de lectura. Al colocar una imagen o
  forma en Editar PDF se pasa solo a «Seleccionar» para moverla.
- **Barra del visor simple, sin duplicados**: flechas de página,
  «X / N», − / + con porcentaje y un solo icono de ajustar a la
  página. Fuera los textos «Ajustar página/ancho», el botón 100 % y
  las flechitas de los campos, que duplicaban a los botones. La barra
  solo aparece donde se coloca o inspecciona algo sobre la hoja:
  Editar PDF, Firmar, Organizar, Recortar márgenes, Tapar datos y
  Marca de agua. En el resto la vista previa va sin barra.
- **Organizar**: los botones de mover la hoja elegida ahora dicen
  «Subir» y «Bajar». El arrastre imán no cambió.

## Novedades de la 0.4

- **Zoom y navegación en el visor**: barra flotante inferior con
  página anterior/siguiente, «página X / N» editable y zoom − / + con
  porcentaje (simplificada en la 0.4.1, ver arriba). También Ctrl +
  rueda para zoom y arrastre (o botón central) para desplazar la
  página cuando no cabe. Lo que se ve a cualquier zoom es lo que se
  guarda: firma, recorte, redacción y marca mantienen sus
  coordenadas.
- **Nueva herramienta «Editar PDF»** (14 en total, en Editar): barra
  superior con Seleccionar, Añadir texto, Añadir imagen, Dibujar a
  mano y Formas (rectángulo, elipse, línea, flecha); lista de
  elementos a la derecha (elegir, eliminar, traer delante / mandar
  detrás) y propiedades del elegido (texto, tipografía del sistema,
  tamaño, color, grosor). Todo elemento se arrastra y se redimensiona
  sobre la página.
- **Editar el texto que ya trae el documento**: con «Seleccionar»
  tocas un texto y puedes cambiar su contenido, tamaño y color; al
  guardar se borra el original y se escribe el nuevo en su lugar.
  Límites honestos: la fuente exacta puede no coincidir (se usa una
  parecida o la del sistema si está), si el texto nuevo es más largo
  puede no caber ni refluir como en Word, y en escaneados sin capa de
  texto no hay nada que editar (pero sí puedes añadir encima).
- **Organizar páginas arreglado**: las miniaturas de la izquierda se
  arrastran en ambas direcciones (2→1 y 2→3) con indicador de
  inserción y efecto imán (cada hoja cae en su lugar); al centro ves
  la hoja elegida en grande con zoom y a la derecha girar/quitar/
  restaurar. Antes arrastrar hacia atrás fallaba.
- **Páginas rotadas (90/180/270°)**: firma, Editar PDF (añadir y
  editar texto existente), recortar márgenes, tapar datos y marca de
  agua trabajan sobre la página tal como se ve: lo que muestra la
  vista previa es donde cae al guardar, derecho y en su sitio. Antes
  en páginas rotadas caía en otra esquina o de lado, y el rectángulo
  de tapar datos no borraba nada.
- **Firmar de tres maneras**: subir imagen, **dibujar** la firma con
  el ratón (color, grosor, deshacer/limpiar, trazo suavizado) o
  **escribir** tu nombre con una tipografía manuscrita de las que
  tenga tu Windows (Segoe Script, Brush Script MT, Lucida
  Handwriting…; se detectan solas y ves la vista previa). Las tres
  producen la firma con fondo transparente que arrastras sobre la
  página como siempre.

## Novedades de la 0.3

- **Inicio como el de la referencia, con identidad propia**: barra
  superior con accesos rápidos (Unir, Dividir, Comprimir), título
  grande, filtros por categoría en píldoras (Todos, Organizar,
  Convertir, Editar, Seguridad) y tarjetas limpias con icono dibujado,
  nombre y descripción corta.
- **Cada herramienta es un editor**: miniaturas a la **izquierda**,
  página grande al centro sobre fondo neutro y opciones a la
  **derecha**, con el botón principal grande abajo a la derecha
  («Firmar», «Fusionar», «Recortar página»…).
- **Menos botones, más arrastrar**: zona grande para soltar archivos o
  hacer clic, salida automática con un «Cambiar…» discreto y lo
  avanzado plegado tras «Opciones avanzadas». Arrastrar es la vía
  principal (firma, páginas, archivos, asas de recorte, rectángulo
  para tapar datos), con botones pequeños como alternativa.
- **Tema claro / oscuro**: botón arriba a la derecha; la app recuerda
  tu elección. La página de la vista previa se queda blanca en ambos.
- **«Recortar márgenes de la página»** (antes «Recortar»): recorta los
  bordes de la hoja, no una imagen. Arrastras las asas naranjas sobre
  la página; los porcentajes quedan en opciones avanzadas.
- **Tapar datos dibujando**: además de buscar texto, arrastras sobre
  la página para dibujar el rectángulo negro que se borrará.

De la 0.2 se mantiene: vista previa en todas las herramientas, firma
arrastrable con tamaño en cm, organizar/separar con miniaturas y los
botones «Mover antes» / «Mover después» para el orden de las listas.

Reglas de la casa:

- El archivo original **nunca** se sobrescribe: la salida siempre es un
  archivo nuevo (la app rechaza guardar encima de la entrada).
- Sin cuentas, sin red, sin rastreo. Si la subes a GitHub, cualquiera
  puede verificarlo leyendo el código.

## Cómo correrla en Windows

Necesitas Python 3.11 o más nuevo (desde python.org, marcando
"Add python.exe to PATH" al instalar).

```bat
cd pdf-privado
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

La primera vez tarda un poco descargando PySide6 y compañía; después
arranca directo con `python main.py` (con el entorno activado).

## Herramientas (versión 1: 14)

| Herramienta | Estado |
|---|---|
| Fusionar PDF | ✅ Conserva marcadores/índice si el PDF los trae |
| Dividir PDF | ✅ Rangos `1, 3, 5-8`, en el orden escrito, sin duplicados |
| Organizar páginas | ✅ Miniaturas a la izquierda con arrastre imán en ambas direcciones, hoja grande al centro, girar/quitar/restaurar |
| Comprimir PDF | ✅ Muestra peso antes/después; en escaneados puede bajar poco |
| PDF a Word | ✅ Con pdf2docx; en escaneados no saca texto (sin OCR) |
| PDF a imágenes | ✅ JPG/PNG, DPI elegible, páginas elegibles |
| Imágenes a PDF | ✅ Carta, A4 o ajustar a la imagen |
| Firmar PDF | ✅ Subir imagen, dibujar la firma o escribirla con tipografía manuscrita; arrastrar sobre la página |
| Editar PDF | ✅ Añadir texto/imagen/formas/dibujo y editar el texto existente (ver límites arriba) |
| Marca de agua y números | ✅ Texto diagonal + numeración `n / total` |
| Proteger / desbloquear | ✅ AES-256; desbloquear solo con la contraseña correcta |
| Extraer imágenes | ✅ Las incrustadas, tal cual están |
| Recortar márgenes de la página | ✅ Asas arrastrables sobre la hoja (ajusta el cropbox); porcentajes en avanzado |
| Tapar datos sensibles | ✅ Redacción real dibujando rectángulos o por texto buscado |

Ojo con **Tapar datos**: busca el texto exacto en el PDF y lo elimina
del archivo (no lo cubre con un rectángulo negro). Si un texto no se
encuentra, la app avisa y **no guarda nada**, para que nunca creas que
algo quedó tapado cuando no fue así. En escaneados el texto no se puede
buscar, pero sí dibujar el rectángulo sobre la página.

Y con **Recortar márgenes**: solo ajusta la zona visible (cropbox); el
contenido recortado sigue dentro del archivo. Para borrar datos usa
Tapar datos.

### Fase 2 (después)

- **PDF a Excel** — detectar tablas es impreciso; hay que probarlo con
  PDFs reales antes de prometer calidad.
- **Office a PDF** — dependerá de que la PC tenga LibreOffice o Word
  instalado; si no está, la herramienta se mostrará desactivada.
- **Reparar PDF** — con pikepdf/qpdf; solo rescata algunos tipos de daño.

Quedaron fuera a propósito: extraer texto, metadatos y OCR.

## Estructura

```
pdf-privado/
├── main.py                  Punto de entrada
├── requirements.txt
├── app/
│   ├── core/                Núcleo sin interfaz y sin red
│   │   ├── errores.py       ErrorPDF: errores claros en español
│   │   ├── utilidades.py    Validaciones (nunca sobrescribir el original)
│   │   ├── paginas.py       Fusionar, separar, organizar
│   │   ├── convertir.py     PDF↔Word/imágenes, extraer imágenes
│   │   ├── editar.py        Comprimir, insertar, marca, recortar, tapar
│   │   └── seguridad.py     Proteger / desbloquear
│   └── ui/                  Interfaz PySide6
│       ├── tema.py          Temas claro/oscuro y colores por categoría
│       ├── iconos.py        Iconos dibujados con QPainter (sin emoji)
│       ├── previsualizacion.py  Lienzo: página, overlays, firma, asas, dibujo
│       ├── herramientas.py  Definición de las 14 herramientas
│       ├── paneles.py       Editor: miniaturas izq., página centro, opciones der.
│       └── ventana_principal.py
└── tests/
    ├── test_core.py         Pruebas del núcleo (generan sus propios PDF)
    ├── test_editar_avanzado.py  Editar PDF y reemplazo de texto
    └── test_casos_borde.py  Rotadas, protegido, transparencia, acentos, +60 págs.
```

El núcleo no sabe nada de la interfaz: cada herramienta es una función
que recibe rutas/opciones, devuelve la ruta resultante y lanza
`ErrorPDF` con un mensaje claro si algo sale mal. Así se puede probar
sin abrir la ventana y agregar herramientas sin tocar las demás.

## Pruebas

```bat
python -m unittest discover -s tests -v
```

Generan PDF e imágenes de prueba por código y prueban las 14
herramientas, el parser de páginas inválido, la posición libre de la
firma (exacta y nunca fuera de la página), contraseña correcta e
incorrecta, que la salida igual a la entrada se rechaza y los casos
borde: páginas rotadas 90/180/270° en firma/Editar/recortar/tapar/
marca, PDF protegido sin archivo de salida, firma PNG transparente,
reemplazo con acentos y ñ, y organizar con más de 60 páginas.

## Generar el .exe

Hay dos caminos, ambos usan el mismo `pdf-privado.spec` de PyInstaller
(un solo ejecutable, sin consola, con icono propio):

**Opción A — en tu PC con Windows, un clic.** Doble clic a
`build_exe.bat`: busca Python, crea el entorno `.venv` si no existe,
instala las dependencias de `requirements-build.txt`, compila y deja
el resultado en `dist\PDF Privado.exe`. Solo necesitas Python 3.11+
instalado con «Add python.exe to PATH».

**Opción B — que lo compile GitHub.** Al subir el repositorio, el
workflow `.github/workflows/build-exe.yml` corre en máquinas de
GitHub: un job Windows compila el .exe y un job Ubuntu el binario de
Linux; ambos instalan Python 3.12 y las dependencias, corren las
pruebas del núcleo y dejan el resultado como *artifact* descargable
en la pestaña **Actions**. Si creas un tag `v*` (p. ej. `v1.1`),
además los adjunta a la **Release** de ese tag, listos para que
cualquiera los descargue.

## Linux

El binario de Linux es el mismo empaquetado (PyInstaller onefile, un
solo archivo). Descarga `pdf-privado-linux-x86_64.tar.gz` de la
Release, descomprime y ejecuta:

```bash
tar -xzf pdf-privado-linux-x86_64.tar.gz
chmod +x "PDF Privado"
./"PDF Privado"
```

El paquete trae también `pdf-privado.desktop` y el icono
`pdf-privado.png` para integrarlo al menú de aplicaciones (copia el
`.desktop` a `~/.local/share/applications/` y el icono a
`~/.local/share/icons/`, ajustando `Exec=` a la ruta del binario).

Si tu distro no trae las librerías gráficas que Qt necesita
(Debian/Ubuntu):

```bash
sudo apt install libegl1 libgl1 libxkbcommon-x11-0
```

Para compilarlo tú en Linux: `./build_linux.sh` (equivalente al
`.bat` de Windows; deja el binario en `dist/PDF Privado`).

A mano, equivalente a lo anterior:

```bat
pip install -r requirements-build.txt
pyinstaller --noconfirm --clean pdf-privado.spec
```

Nota: PyInstaller no compila cruzado; el .exe de Windows se genera en
Windows (tu PC o GitHub Actions), no desde Linux/macOS.

## Licencia: AGPL-3.0

Este proyecto se publica bajo la **GNU Affero General Public License
v3.0** (texto completo en [`LICENSE`](LICENSE)). ¿Por qué esa? La app
usa **PyMuPDF**, que es AGPL-3.0 (o licencia comercial de Artifex), y
`pdf2docx` depende de PyMuPDF. Al distribuir el .exe, la AGPL pide que
el código fuente correspondiente esté disponible bajo la misma
licencia: por eso el .exe se publica junto a este repositorio, que es
ese código fuente. Puedes usar, estudiar, modificar y compartir la
app; si repartes una versión modificada, también debe ir con su código
fuente bajo AGPL-3.0.

Esto no es asesoría legal; es el resumen práctico.
